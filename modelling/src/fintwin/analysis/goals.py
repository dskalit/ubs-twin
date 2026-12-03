"""Goal probabilities and paired comparisons with the baseline (plan 04 §2)."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from fintwin.engine.months import months_between
from fintwin.engine.simulate import BranchRun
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

    def to_json(self) -> dict:
        return {"goal_id": self.goal_id, "name": self.name, "target_chf": round(self.target_chf, 2),
                "target_month": self.target_month, "in_horizon": self.in_horizon,
                "probability": None if self.probability is None else round(self.probability, 4),
                "mc_standard_error": None if self.mc_standard_error is None else round(self.mc_standard_error, 5)}


def goal_probability(liquid_at_target: np.ndarray, target_chf: float) -> tuple[float, float]:
    """``(p, standard error)`` of ``P(liquid >= target)``; ``se = sqrt(p (1 - p) / N)``."""
    p = float((liquid_at_target >= target_chf).mean())
    return p, math.sqrt(p * (1.0 - p) / len(liquid_at_target))


def goal_results(goals: list[Goal], run: BranchRun) -> list[GoalResult]:
    """One result per profile goal. A goal whose target month is outside ``[0, T)`` months of the run gets
    ``in_horizon = False`` and no probability (after the horizon; goals before the start month are flagged
    ``before_start`` for the text)."""
    liquid = run.liquid
    T = liquid.shape[1]
    out = []
    for g in goals:
        t = months_between(run.months[0], g.target_month)
        if 0 <= t < T:
            p, se = goal_probability(liquid[:, t], g.target_chf)
            out.append(GoalResult(g.goal_id, g.name, g.target_chf, g.target_month, True, p, se))
        else:
            out.append(GoalResult(g.goal_id, g.name, g.target_chf, g.target_month, False, None, None, t < 0))
    return out


def paired_delta(branch: BranchRun, baseline: BranchRun, branch_goals: list[GoalResult],
                 baseline_goals: list[GoalResult]) -> dict:
    """``delta_vs_baseline`` of a branch: with common random numbers the paths of both runs are paired, so
    the per-path difference of end net worth is meaningful. ``p_better_than_baseline`` is the share of paths
    where the branch is strictly higher (a branch against itself gives 0)."""
    diff = branch.net_worth[:, -1] - baseline.net_worth[:, -1]
    base_p = {g.goal_id: g.probability for g in baseline_goals}
    goal_diffs = [{"goal_id": g.goal_id, "difference": round(g.probability - base_p[g.goal_id], 4)}
                  for g in branch_goals if g.probability is not None and base_p.get(g.goal_id) is not None]
    return {"net_worth_end_median_difference": round(float(np.median(diff)), 2),
            "p_better_than_baseline": round(float((diff > 0).mean()), 4),
            "goal_probability_differences": goal_diffs}
