"""``run_request``: every branch plus the baseline, simulated and ready for analysis (plan 03 §3, §8, §9).

Assembling the full ``ScenarioResult`` (summary metrics, breakdown, value of information, text) is plan 04's
job; this module gives it everything it needs per branch: the compiled timeline, the full-size ``BranchRun``
and the expected path. Branches are simulated independently with the same seed, so common random numbers hold
by construction (plan 03 §6).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from fintwin.engine.expected import ExpectedPath, expected_path
from fintwin.engine.home import apply_home_checks
from fintwin.engine.request import Branch, ScenarioRequest, enumerate_branches, parse_request
from fintwin.engine.simulate import BranchRun, simulate_branch
from fintwin.engine.timeline import Timeline, compile_branch
from fintwin.profile.models import Profile


@dataclass
class BranchOutcome:
    """One branch: its definition, compiled timeline, full-size run and (optional) expected path."""

    branch: Branch
    timeline: Timeline
    run: BranchRun
    expected: ExpectedPath | None


@dataclass
class RunOutput:
    """Output of :func:`run_request`: outcomes in order (baseline first)."""

    request: ScenarioRequest
    profile_id: str
    outcomes: list[BranchOutcome]
    warnings: list[tuple[str, str, str]] = field(default_factory=list)  # (code, message, branch_id)

    @property
    def baseline(self) -> BranchOutcome:
        return self.outcomes[0]

    def by_id(self, branch_id: str) -> BranchOutcome:
        return next(o for o in self.outcomes if o.branch.branch_id == branch_id)

    def to_json_dict(self, quantiles: tuple[int, ...] | None = None) -> dict[str, Any]:
        """Deterministic JSON-ready digest (quantile series rounded to 2 decimals, expected path, tallies);
        used by the determinism test and as a stable fingerprint of a run."""
        qs = quantiles or self.request.options.quantiles
        return {"profile_id": self.profile_id, "seed": self.request.seed, "n_paths": self.request.n_paths,
                "start_month": self.request.start_month, "horizon_months": self.request.horizon_months,
                "warnings": [{"code": c, "message": m, "branch_id": b} for c, m, b in self.warnings],
                "branches": [_outcome_json(o, qs) for o in self.outcomes]}

    def to_json(self) -> str:
        return json.dumps(self.to_json_dict(), sort_keys=True, separators=(",", ":"))


def _q(arr: np.ndarray, qs: tuple[int, ...]) -> dict[str, list[float]]:
    pct = np.percentile(arr, list(qs), axis=0, method="linear")
    return {f"p{q}": [round(float(v), 2) for v in row] for q, row in zip(qs, pct, strict=True)}


def _outcome_json(o: BranchOutcome, qs: tuple[int, ...]) -> dict[str, Any]:
    run = o.run
    doc: dict[str, Any] = {
        "branch_id": run.branch_id, "label_path": list(run.label_path), "status": run.status,
        "messages": run.messages, "warnings": [list(w) for w in run.warnings],
        "events": [{"id": e.event_id, "template": e.template, "start": e.start_t, "end": e.end_t}
                   for e in run.events],
        "months": run.months,
        "series": {"cash": _q(run.cash, qs), "investments": _q(run.investments, qs),
                   "debt": _q(run.debt, qs), "net_worth": _q(run.net_worth, qs)},
        "tallies": {k: round(float(np.mean(v)), 6) for k, v in sorted(run.tallies.items())},
    }
    if o.expected is not None:
        ep = o.expected
        doc["expected_path"] = {
            "cash": [round(float(v), 2) for v in ep.cash], "net_worth": [round(float(v), 2) for v in ep.net_worth],
            "line_items": [{"item_id": li.item_id, "values": [round(float(v), 2) for v in li.values],
                            "segments": [{"from_t": s.from_t, "to_t": s.to_t, "formula": s.formula,
                                          "inputs": [[i.name, i.value if isinstance(i.value, str)
                                                      else round(float(i.value), 6), i.origin, i.source_id]
                                                     for i in s.inputs]} for s in li.segments]}
                           for li in ep.line_items]}
    return doc


def run_request(request: ScenarioRequest | Mapping[str, Any], profile: Profile, *,
                n_paths: int | None = None) -> RunOutput:
    """Parse (if a dict), compile and simulate the baseline and every branch of the request.

    ``n_paths`` overrides the request's path count (tests, quick previews). Raises ``RequestError`` for an
    invalid request (HTTP 422).
    """
    if not isinstance(request, ScenarioRequest):
        request = parse_request(dict(request), profile)
    if n_paths is not None:
        request = request.with_n_paths(n_paths)
    outcomes: list[BranchOutcome] = []
    warnings: list[tuple[str, str, str]] = []
    for branch in enumerate_branches(request):
        timeline = compile_branch(profile, branch, request)
        run = simulate_branch(profile, timeline, request)
        expected = expected_path(profile, timeline, request) if request.options.include_expected_path else None
        if timeline.home is not None:  # equity / affordability / cash checks on the expected path (plan 03 §4.6)
            checked = expected or expected_path(profile, timeline, request)
            apply_home_checks(timeline, run, checked.run)
        outcomes.append(BranchOutcome(branch, timeline, run, expected))
        warnings += [(c, m, branch.branch_id) for c, m in sorted(set(run.warnings))]  # compile + run time
    return RunOutput(request, profile.profile_id, outcomes, warnings)
