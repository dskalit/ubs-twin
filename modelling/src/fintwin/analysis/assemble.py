"""``scenario_result``: the single entry point that turns a profile and a request into a ``ScenarioResult``
(plan 04; ``contracts/scenario-result.schema.json``).

Steps: ``run_request`` simulates the baseline and every branch at full size (plan 03); for each branch this
module adds series and summary metrics, goal probabilities with Monte Carlo standard errors, paired
comparisons with the baseline, shock splits and worst-decile drivers, the expected path with traces, the
uncertainty breakdown and the value of information (analysis-size re-runs, computed once when identical), and
deterministic English text. Sources, assumptions and warnings are collected over all branches.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from typing import Any

import numpy as np

import fintwin
from fintwin.analysis.breakdown import Breakdown, uncertainty_breakdown
from fintwin.analysis.goals import GoalResult, goal_results, paired_delta
from fintwin.analysis.runs import AnalysisRuns
from fintwin.analysis.splits import shock_splits, worst_decile_drivers
from fintwin.analysis.summary import output_points, quantile_mc_se, series_block, summary_metrics
from fintwin.analysis.voi import value_of_information
from fintwin.engine.config import load_engine_config
from fintwin.engine.run import BranchOutcome, RunOutput, run_request
from fintwin.explain import text
from fintwin.explain.citations import collect_assumptions, collect_sources, used_inputs
from fintwin.explain.templates import DISCLAIMER, GROUP_LABELS
from fintwin.explain.trace import expected_path_json
from fintwin.profile.models import Profile
from fintwin.reference import catalog

SCHEMA_VERSION = "1.2.0"  # result schema: 1.1.0 added summary.net_worth_end_mc_se, 1.2.0 source_note (requests stay 1.0.0)
BASELINE_LABEL = "Nothing changes"


def reference_data_hash() -> str:
    """First 16 hex digits of the SHA-256 over ``catalog.csv``, ``sources.csv`` and ``tables/*.csv`` of the
    reference folder in use (names and bytes, sorted)."""
    root = catalog.reference_dir()
    files = [p for p in (root / "catalog.csv", root / "sources.csv") if p.exists()]
    files += sorted((root / "tables").glob("*.csv"))
    digest = hashlib.sha256()
    for path in files:
        digest.update(path.relative_to(root).as_posix().encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()[:16]


def _end_quantiles(outcome: BranchOutcome) -> tuple[float, float, float]:
    """(p5, p50, p95) of the end net worth for the headline sentence, whatever quantiles were requested."""
    p5, p50, p95 = np.percentile(outcome.run.net_worth[:, -1], [5, 50, 95], method="linear")
    return float(p5), float(p50), float(p95)


def _funding_gap_sentence(outcome: BranchOutcome) -> str | None:
    gap = outcome.run.funding_gap[:, -1]
    share = float((gap > 0).mean())
    if share <= 0:
        return None
    return text.funding_gap_sentence(share, float(np.median(gap[gap > 0])))


def _text_block(outcome: BranchOutcome, goals: list[GoalResult], delta: dict | None,
                breakdown: Breakdown | None) -> dict[str, Any]:
    p5, p50, p95 = _end_quantiles(outcome)
    median_se = quantile_mc_se(outcome.run.net_worth[:, -1], (50,))["p50"]
    headline = text.headline(outcome.run.months[-1], p50, p5, p95, median_se)
    gap = _funding_gap_sentence(outcome)
    if gap:
        headline = f"{headline} {gap}"
    top = breakdown.top if breakdown is not None else None
    return {
        "headline": headline,
        "goal_lines": [text.goal_line(g.name, g.target_month, g.probability, g.in_horizon, g.before_start)
                       for g in goals],
        "comparison": None if delta is None else text.comparison(delta["net_worth_end_median_difference"],
                                                                 delta["p_better_than_baseline"]),
        "uncertainty": None if top is None else text.uncertainty(GROUP_LABELS[top.group], top.share),
    }


def _events_json(outcome: BranchOutcome) -> list[dict]:
    months, T = outcome.run.months, len(outcome.run.months)
    out = []
    for e in outcome.run.events:
        # end_t is exclusive; the last month of the event is shown, open ended or past the horizon -> null
        end = None if e.end_t is None or e.end_t > T else months[e.end_t - 1]
        out.append({"event_id": e.event_id, "template": e.template, "label": e.label,
                    "start_month": months[e.start_t], "end_month": end})
    return out


def _branch_block(profile: Profile, out: RunOutput, outcome: BranchOutcome, runs: AnalysisRuns,
                  baseline_goals: list[GoalResult]) -> tuple[dict[str, Any], Breakdown | None]:
    opts = out.request.options
    qs = opts.quantiles
    run = outcome.run
    goals = goal_results(profile.goals, run)
    delta = None if outcome.branch.is_baseline else paired_delta(run, out.baseline.run, goals, baseline_goals)
    breakdown = uncertainty_breakdown(outcome, runs) if opts.include_uncertainty_breakdown else None
    voi = value_of_information(profile, outcome, runs) if opts.include_value_of_information else []
    points = output_points(run.cash.shape[1], opts.output_resolution)
    expected = outcome.expected
    block = {
        "branch_id": run.branch_id,
        "label_path": [BASELINE_LABEL] if outcome.branch.is_baseline else list(run.label_path),
        "is_baseline": outcome.branch.is_baseline,
        "status": run.status, "messages": list(run.messages), "events": _events_json(outcome),
        "series": series_block(run, qs, opts.output_resolution),
        "summary": {**summary_metrics(run, qs), "goals": [g.to_json() for g in goals], "delta_vs_baseline": delta},
        "shock_splits": shock_splits(run), "worst_decile_drivers": worst_decile_drivers(run),
        "expected_path": None if expected is None else expected_path_json(expected, points),
        "uncertainty_breakdown": None if breakdown is None else breakdown.to_json(),
        "value_of_information": voi,
        "text": _text_block(outcome, goals, delta, breakdown),
    }
    return block, breakdown


def _warnings(out: RunOutput, problems: list[tuple[str, str]]) -> list[dict[str, str]]:
    rows = {(c, m, b) for c, m, b in out.warnings} | {(c, m, "") for c, m in problems}
    return [{"code": c, "message": m, **({"branch_id": b} if b else {})} for c, m, b in sorted(rows)]


def scenario_result(profile: Profile, request: Mapping[str, Any], *, analysis_n_paths: int | None = None
                    ) -> dict[str, Any]:
    """The full ``ScenarioResult`` (JSON-ready dict) of ``request`` for ``profile``.

    Deterministic: identical inputs give identical JSON. ``analysis_n_paths`` overrides the engine config
    (``engine.json``) for the re-runs of the breakdown and the value of information. Raises the engine's
    ``RequestError`` (HTTP 422) for an invalid request.
    """
    out = run_request(request, profile)
    req = out.request
    n_analysis = int(analysis_n_paths if analysis_n_paths is not None else load_engine_config()["analysis_n_paths"])
    runs = AnalysisRuns(profile, out, n_analysis)
    baseline_goals = goal_results(profile.goals, out.baseline.run)
    branches, habits_share = [], {}
    for outcome in out.outcomes:
        block, breakdown = _branch_block(profile, out, outcome, runs, baseline_goals)
        branches.append(block)
        share = None if breakdown is None else breakdown.share_of("habits")
        habits_share[outcome.branch.branch_id] = None if share is None else round(share, 4)
    timelines = [o.timeline for o in out.outcomes]
    used = used_inputs(timelines, [[s for li in o.expected.line_items for s in li.segments]
                                   for o in out.outcomes if o.expected])
    extra_ids = [(a.source_id, a.quality if a.quality in ("estimate", "placeholder") else None)
                 for tl in timelines for a in tl.assumptions if a.source_id]
    sources, problems = collect_sources(used, extra_ids)
    conf = profile.confidence
    return {
        "schema_version": SCHEMA_VERSION, "request_id": req.request_id, "profile_id": out.profile_id,
        "engine_version": fintwin.__version__, "reference_data_hash": reference_data_hash(), "seed": req.seed,
        "n_paths": req.n_paths, "start_month": req.start_month, "horizon_months": req.horizon_months,
        "output_resolution": req.options.output_resolution, "quantiles": list(req.options.quantiles),
        "disclaimer": DISCLAIMER,
        "confidence": {"overall": round(conf.overall, 6),
                       "projected_overall_after_6_more_months": round(conf.projected_overall_after_6_more_months, 6),
                       "net_flow_mean_chf": round(conf.net_flow_mean_chf, 2),
                       "net_flow_ci90_chf": [round(v, 2) for v in conf.net_flow_ci90_chf],
                       "habits_share_by_branch": habits_share},
        "baseline_branch_id": "baseline", "branches": branches, "sources": sources,
        "assumptions": collect_assumptions(used, timelines), "warnings": _warnings(out, problems),
    }
