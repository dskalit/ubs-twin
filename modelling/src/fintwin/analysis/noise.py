"""Noise rule of plan 04 §4/§5: a reduction of the standard deviation is only reported when it is clearly
larger than the Monte Carlo noise of the two analysis runs it compares.

``sd_reduction = sd(full) - sd(re-run)`` of end net worth. Its standard error comes from a paired bootstrap:
the same resampled path indices (B = 200, named stream ``analysis.bootstrap``, request seed) are applied to
both runs, whose paths are paired by common random numbers. A reduction below 2 standard errors is treated as 0.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from fintwin.rng import named_stream

BOOTSTRAP_STREAM = "analysis.bootstrap"
BOOTSTRAP_DRAWS = 200
SE_FACTOR = 2.0


def bootstrap_indices(seed: int, n_paths: int, draws: int = BOOTSTRAP_DRAWS) -> np.ndarray:
    """``(draws, n_paths)`` resampled path indices of the named stream (identical for every comparison)."""
    return named_stream(seed, BOOTSTRAP_STREAM).integers(0, n_paths, size=(draws, n_paths), dtype=np.int32)


@dataclass(frozen=True)
class SdReduction:
    """``raw`` = sd(full) - sd(other); ``se`` its bootstrap standard error; ``value`` the reported reduction:
    ``raw`` if it is at least 2 standard errors above 0, else 0."""

    raw: float
    se: float

    @property
    def measurable(self) -> bool:
        return self.raw > 0 and self.raw >= SE_FACTOR * self.se

    @property
    def value(self) -> float:
        return self.raw if self.measurable else 0.0


def sd_reduction(y_full: np.ndarray, y_other: np.ndarray, idx: np.ndarray) -> SdReduction:
    """The reduction of the sample sd from ``y_full`` to ``y_other`` (paired ``(N,)`` arrays) and its
    paired-bootstrap standard error using the path indices ``idx``."""
    raw = float(np.std(y_full, ddof=1) - np.std(y_other, ddof=1))
    boot = np.std(y_full[idx], axis=1, ddof=1) - np.std(y_other[idx], axis=1, ddof=1)
    return SdReduction(raw, float(np.std(boot, ddof=1)))
