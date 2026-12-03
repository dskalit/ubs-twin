"""Goal probabilities, goal readings and paired comparisons with the baseline or another branch (plan 04 §2,
plan 09 §7)."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from fintwin.analysis.summary import quantile_values
from fintwin.engine.config import load_engine_config
from fintwin.engine.months import months_between
from fintwin.engine.request import DEFAULT_QUANTILES
from fintwin.engine.simulate import BranchRun
from fintwin.explain.trace import r2
from fintwin.profile.models import Goal


@dataclass(frozen=True)
class GoalResult:
    goal_id: str
    name: str
    target_chf: float
    target_month: str
    in_horizon: bool
    probability: float | None
    mc_standard_error: float | None
    before_start: bool = False
    target_index: int | None = None  # month index of the target in the run (None outside the horizon)
    liquid_at_target: dict[str, float] | None = None  # quantiles of liquid assets at the target month
    median_gap_chf: float | None = None  # target - median liquid at the target (positive = short)
    month_median_reaches_target: str | None = None  # first month the median of liquid assets is >= target

    def to_json(self) -> dict:
        return {"goal_id": self.goal_id, "name": self.name, "target_chf": round(self.target_chf, 2),
                "target_month": self.target_month, "in_horizon": self.in_horizon,
                "probability": None if self.probability is None else round(self.probability, 4),
                "mc_standard_error": None if self.mc_standard_error is None else round(self.mc_standard_error, 5),
                "liquid_at_target": self.liquid_at_target, "median_gap_chf": self.median_gap_chf,
                "month_median_reaches_target": self.month_median_reaches_target}


def goal_probability(liquid_at_target: np.ndarray, target_chf: float) -> tuple[float, float]:
    """``(p, standard error)`` of ``P(liquid >= target)``; ``se = sqrt(p (1 - p) / N)``."""
    p = float((liquid_at_target >= target_chf).mean())
    return p, math.sqrt(p * (1.0 - p) / len(liquid_at_target))


def goal_results(goals: list[Goal], run: BranchRun, qs: tuple[int, ...] = DEFAULT_QUANTILES) -> list[GoalResult]:
    """One result per profile goal. A goal whose target month is outside ``[0, T)`` months of the run gets
    ``in_horizon = False`` and no probability or reading (after the horizon; goals before the start month are
    flagged ``before_start`` for the text). In the horizon the goal also gets its readings (plan 09 §7.2): the
    quantiles ``qs`` of liquid assets at the target month, the gap of the median to the target and the first
    month in which the median of liquid assets reaches the target."""
    liquid = run.liquid
    median_by_month = None
    T = liquid.shape[1]
    out = []
    for g in goals:
        t = months_between(run.months[0], g.target_month)
        if 0 <= t < T:
            p, se = goal_probability(liquid[:, t], g.target_chf)
            if median_by_month is None:
                median_by_month = np.percentile(liquid, 50, axis=0, method="linear")
            reached = np.flatnonzero(median_by_month >= g.target_chf)
            out.append(GoalResult(
                g.goal_id, g.name, g.target_chf, g.target_month, True, p, se, False, t,
                quantile_values(liquid[:, t], qs), r2(g.target_chf - float(median_by_month[t])),
                run.months[int(reached[0])] if len(reached) else None))
        else:
            out.append(GoalResult(g.goal_id, g.name, g.target_chf, g.target_month, False, None, None, t < 0))
    return out


def _paired_goal_stats(branch: BranchRun, reference: BranchRun, branch_goals: list[GoalResult],
                       reference_goals: list[GoalResult]) -> list[dict]:
    """Per goal in the horizon on both runs (unrounded): the two probabilities, their difference
    ``branch - reference`` and its Monte Carlo standard error ``sd(paired indicator difference) / sqrt(N)``
    (paths are paired by common random numbers; ``None`` when the goal has no ``target_index``)."""
    ref_by_id = {g.goal_id: g for g in reference_goals}
    out = []
    for g in branch_goals:
        r = ref_by_id.get(g.goal_id)
        if g.probability is None or r is None or r.probability is None:
            continue
        se = None
        if g.target_index is not None:
            hit = branch.liquid[:, g.target_index] >= g.target_chf
            ref_hit = reference.liquid[:, g.target_index] >= r.target_chf
            d = hit.astype(float) - ref_hit.astype(float)
            se = float(d.std(ddof=1) / math.sqrt(len(d))) if len(d) > 1 else 0.0
        out.append({"goal": g, "p": g.probability, "p_ref": r.probability, "difference": g.probability - r.probability,
                    "se": se})
    return out


def paired_delta(branch: BranchRun, baseline: BranchRun, branch_goals: list[GoalResult],
                 baseline_goals: list[GoalResult], *, reference: bool = False) -> dict:
    """``delta_vs_baseline`` of a branch: with common random numbers the paths of both runs are paired, so
    the per-path difference of end net worth is meaningful. ``p_better_than_baseline`` is the share of paths
    where the branch is strictly higher (a branch against itself gives 0). Each goal difference carries the
    Monte Carlo standard error of the paired difference. With ``reference = True`` the other run is any
    branch: the key is ``p_better_than_reference`` (plan 09 §7.3; the caller adds ``reference_branch_id``)."""
    diff = branch.net_worth[:, -1] - baseline.net_worth[:, -1]
    goal_diffs = []
    for st in _paired_goal_stats(branch, baseline, branch_goals, baseline_goals):
        item = {"goal_id": st["goal"].goal_id, "difference": round(st["difference"], 4)}
        if st["se"] is not None:
            item["mc_standard_error"] = round(st["se"], 5)
        goal_diffs.append(item)
    better = "p_better_than_reference" if reference else "p_better_than_baseline"
    return {"net_worth_end_median_difference": round(float(np.median(diff)), 2),
            better: round(float((diff > 0).mean()), 4),
            "goal_probability_differences": goal_diffs}


def goal_conflicts(branch: BranchRun, reference: BranchRun, branch_goals: list[GoalResult],
                   reference_goals: list[GoalResult]) -> list[dict]:
    """Goals whose probability on ``branch`` is lower than on ``reference`` by at least ``goal_conflict.min_drop_pp``
    percentage points and by more than ``min_se_multiple`` standard errors of the paired difference (plan 09 §7.2).
    Each item: ``goal`` (GoalResult), ``p``, ``p_ref``, in goal order."""
    cfg = load_engine_config()["goal_conflict"]
    min_drop = cfg["min_drop_pp"] / 100.0
    out = []
    for st in _paired_goal_stats(branch, reference, branch_goals, reference_goals):
        drop = -st["difference"]
        if st["se"] is None or drop < min_drop - 1e-9 or not drop > cfg["min_se_multiple"] * st["se"]:
            continue
        out.append({"goal": st["goal"], "p": st["p"], "p_ref": st["p_ref"]})
    return out
