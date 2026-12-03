"""Uncertainty breakdown by source (plan 04 §4, user-facing feature 3).

For the metric ``Y = net_worth_T``: ``Var_full`` from an unfrozen analysis-size run; for each source group
present in the branch a re-run with that group frozen (same seed) gives ``Var_g``;
``reduction_g = max(Var_full - Var_g, 0)``, ``sd_reduction_g = sqrt(Var_full) - sqrt(Var_g)`` (never below 0),
``share_g = reduction_g / sum(reduction)`` (sums to 1 for display) and
``interaction_share = 1 - sum(reduction) / Var_full`` (can be negative: how far the sources interact).

Noise rule (plan 04 §4): a reduction below 2 paired-bootstrap standard errors (``analysis/noise.py``) counts as
0 for ``sd_reduction_chf`` and for the shares; ``interaction_share`` keeps the raw reductions.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Protocol
from dataclasses import dataclass

import numpy as np

from fintwin.analysis.noise import sd_reduction
from fintwin.engine.run import BranchOutcome
from fintwin.explain.templates import GROUP_LABELS, GROUP_ORDER
from fintwin.explain.trace import r2


@dataclass(frozen=True)
class SourceShare:
    group: str
    sd_reduction_chf: float
    share: float


@dataclass(frozen=True)
class Breakdown:
    total_sd_chf: float
    sources: tuple[SourceShare, ...]  # sorted by share (descending), ties in group order
    interaction_share: float

    @property
    def top(self) -> SourceShare | None:
        return self.sources[0] if self.sources and self.sources[0].share > 0 else None

    def share_of(self, group: str) -> float | None:
        return next((s.share for s in self.sources if s.group == group), None)

    def to_json(self) -> dict:
        return {"metric": "net_worth_end", "total_sd_chf": r2(self.total_sd_chf),
                "sources": [{"group": s.group, "label": GROUP_LABELS[s.group],
                             "sd_reduction_chf": r2(s.sd_reduction_chf), "share": round(s.share, 4)}
                            for s in self.sources],
                "interaction_share": round(self.interaction_share, 4)}


def breakdown_from_variances(var_full: float, var_frozen: Mapping[str, float],
                             measurable: Mapping[str, bool] | None = None) -> Breakdown:
    """The shares from ``Var_full`` and the variance with each group frozen (pure arithmetic of §4).
    Groups with ``measurable[g] = False`` (reduction within noise) count as 0 in the shares."""
    raw = {g: max(var_full - v, 0.0) for g, v in var_frozen.items()}
    reductions = {g: (r if (measurable or {}).get(g, True) else 0.0) for g, r in raw.items()}
    total = sum(reductions.values())
    sd_full = math.sqrt(max(var_full, 0.0))
    rows = [SourceShare(g, max(sd_full - math.sqrt(max(var_frozen[g], 0.0)), 0.0) if reductions[g] > 0 else 0.0,
                        reductions[g] / total if total > 0 else 0.0)
            for g in GROUP_ORDER if g in var_frozen]
    rows.sort(key=lambda r: -r.share)  # stable: ties stay in group order
    interaction = 1.0 - sum(raw.values()) / var_full if var_full > 0 else 0.0
    return Breakdown(sd_full, tuple(rows), interaction)


def present_groups(outcome: BranchOutcome) -> list[str]:
    """Groups with something to freeze in this branch: ``salary`` only if a job has an unknown salary."""
    unknown_salary = any(i.kind == "salary" and i.salary is not None and not i.salary.known
                         for i in outcome.timeline.items.values())
    return [g for g in GROUP_ORDER if g != "salary" or unknown_salary]


class RunSource(Protocol):
    """What the breakdown and the value of information need from :class:`fintwin.analysis.runs.AnalysisRuns`."""

    bootstrap_idx: np.ndarray

    def run(self, outcome: BranchOutcome, **kw): ...


def uncertainty_breakdown(outcome: BranchOutcome, runs: RunSource) -> Breakdown:
    """The breakdown of one branch from the analysis-size runs (``runs.run(outcome, freeze=...)``)."""
    y_full = runs.run(outcome).net_worth[:, -1]
    var_full = float(np.var(y_full, ddof=1))
    var_frozen: dict[str, float] = {}
    measurable: dict[str, bool] = {}
    for g in present_groups(outcome):
        y_g = runs.run(outcome, freeze=(g,)).net_worth[:, -1]
        var_frozen[g] = float(np.var(y_g, ddof=1))
        measurable[g] = sd_reduction(y_full, y_g, runs.bootstrap_idx).measurable
    return breakdown_from_variances(var_full, var_frozen, measurable)
