"""Re-runs of a branch for the uncertainty breakdown and value of information (plan 03 §10, plan 04 §4-§5).

Every re-run uses ``analysis_n_paths`` and the request's seed; the unfrozen reference run of that size is the
base of all comparisons (never the headline run, unless it has the same size, in which case it *is* that run).
Identical runs are computed once: runs are cached by their canonical form, e.g. freezing the salary of the
only job equals freezing the group ``salary``, and ``salary_z = {job1: 0}`` equals freezing ``salary:job1``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

import numpy as np

from fintwin.analysis.history import projected_profile
from fintwin.analysis.noise import SdReduction, bootstrap_indices, sd_reduction
from fintwin.engine.run import BranchOutcome, RunOutput
from fintwin.engine.simulate import BranchRun, simulate_branch
from fintwin.engine.timeline import Timeline, compile_branch
from fintwin.profile.models import Profile


class AnalysisRuns:
    """Cache of analysis-size runs of the branches of one :class:`RunOutput`."""

    def __init__(self, profile: Profile, out: RunOutput, n_paths: int, history_months: int = 6) -> None:
        self.profile = profile
        self.out = out
        self.n_paths = n_paths
        self.history_months = history_months
        self._runs: dict[tuple, BranchRun] = {}
        self._projected: Profile | None = None
        self._timelines: dict[str, Timeline] = {}
        self.simulations = 0  # number of simulate_branch calls (for tests)
        self._idx: np.ndarray | None = None

    # -- canonical form -----------------------------------------------------------------------------
    @staticmethod
    def canonical(slots: list[str], freeze: Iterable[str], salary_z: Mapping[str, float] | None
                  ) -> tuple[frozenset[str], tuple[tuple[str, float], ...]]:
        frozen = set(freeze)
        z = dict(salary_z or {})
        for slot in [s for s, v in z.items() if v == 0.0]:  # z = 0 is a frozen salary draw
            frozen.add(f"salary:{slot}")
            del z[slot]
        for slot in z:  # an explicit draw replaces a frozen one
            frozen.discard(f"salary:{slot}")
        if "salary" in frozen:
            frozen = {f for f in frozen if not f.startswith("salary:")}
        elif slots and all(f"salary:{s}" in frozen for s in slots):
            frozen = {f for f in frozen if not f.startswith("salary:")} | {"salary"}
        return frozenset(frozen), tuple(sorted(z.items()))

    # -- noise rule ---------------------------------------------------------------------------------
    @property
    def bootstrap_idx(self) -> np.ndarray:
        if self._idx is None:
            self._idx = bootstrap_indices(self.out.request.seed, self.n_paths)
        return self._idx

    def sd_reduction(self, full: BranchRun, other: BranchRun) -> SdReduction:
        """Reduction of the sd of end net worth from ``full`` to ``other`` with its noise (plan 04 §4)."""
        return sd_reduction(full.net_worth[:, -1], other.net_worth[:, -1], self.bootstrap_idx)

    # -- runs ---------------------------------------------------------------------------------------
    def projected(self) -> Profile:
        if self._projected is None:
            self._projected = projected_profile(self.profile, self.history_months)
        return self._projected

    def _timeline(self, outcome: BranchOutcome, projected: bool) -> Timeline:
        if not projected:
            return outcome.timeline
        key = outcome.branch.branch_id
        if key not in self._timelines:
            self._timelines[key] = compile_branch(self.projected(), outcome.branch, self.out.request)
        return self._timelines[key]

    def run(self, outcome: BranchOutcome, freeze: Iterable[str] = (), salary_z: Mapping[str, float] | None = None,
            *, projected: bool = False) -> BranchRun:
        """The analysis-size run of ``outcome`` with the given freezing / salary draws (cached)."""
        slots = outcome.timeline.job_slots
        frozen, z = self.canonical(slots, freeze, salary_z)
        key = (outcome.branch.branch_id, frozen, z, projected)
        if key not in self._runs:
            if not frozen and not z and not projected and outcome.run.n_paths == self.n_paths:
                self._runs[key] = outcome.run  # the headline run has the analysis size: reuse it
            else:
                profile = self.projected() if projected else self.profile
                self.simulations += 1
                self._runs[key] = simulate_branch(profile, self._timeline(outcome, projected), self.out.request,
                                                  freeze=sorted(frozen), n_paths=self.n_paths,
                                                  salary_z=dict(z) or None)
        return self._runs[key]
