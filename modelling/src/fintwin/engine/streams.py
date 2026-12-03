"""Named random streams, common random numbers and freezing (plan 03 §6).

``named_stream(seed, name)`` is ``default_rng(SeedSequence(entropy=seed, spawn_key=(crc32(name),)))``
(``fintwin.rng``, shared with the profile builder). Names never
contain a branch id, so every branch draws the same numbers from the same source (common random numbers).
Job streams are keyed by job slot ``job<k>`` (k-th ``start_job`` along the branch), the profile's current
job by ``current``. Monthly streams draw ``(n_paths,)`` once per month in month order, whether or not the
item is active, so adding an event never shifts another stream's draws.
"""

from __future__ import annotations

from collections.abc import Iterable

import numpy as np

from fintwin.rng import named_stream

GROUPS = ("habits", "salary", "macro", "shocks")
#: stream name -> source group (plan 03 §6 table; plan 04 §3)
GROUP_OF_PREFIX = {
    "params": "habits", "factor": "habits", "planned": "habits", "noise": "shocks", "events": "shocks",
    "salary": "salary", "jobloss": "shocks", "macro": "macro",
}


stream = named_stream  # engine-internal short name


class MonthlyStream:
    """A stream consumed one month at a time: ``normal()`` / ``uniform()`` return ``(n_paths,)`` arrays.

    Every call draws the next block of ``n_paths`` numbers from the stream's generator. A stream that is used
    with one distribution (``noise/<cat>``, ``salary/<slot>``, ``macro/*``) therefore equals the rows of a
    ``(T, n_paths)`` array drawn at once. ``events/<category>`` mixes the two: each month first
    ``uniform()`` (occurrence) then ``normal()`` (size), so its draws are not two separate ``(T, n_paths)``
    arrays but are fixed by the same order in every branch (common random numbers still hold).
    """

    def __init__(self, seed: int, name: str, n_paths: int) -> None:
        self._rng = stream(seed, name)
        self._n = n_paths

    def normal(self) -> np.ndarray:
        return self._rng.standard_normal(self._n)

    def uniform(self) -> np.ndarray:
        return self._rng.random(self._n)


class StreamFactory:
    """Creates the streams of one run (``seed``, ``n_paths``)."""

    def __init__(self, seed: int, n_paths: int) -> None:
        self.seed = seed
        self.n_paths = n_paths

    def rng(self, name: str) -> np.random.Generator:
        return stream(self.seed, name)

    def monthly(self, name: str) -> MonthlyStream:
        return MonthlyStream(self.seed, name, self.n_paths)

    def normal(self, name: str, shape: tuple[int, ...] | None = None) -> np.ndarray:
        """One block of standard normals, default shape ``(n_paths,)``."""
        return self.rng(name).standard_normal(shape if shape is not None else (self.n_paths,))


def normalise_freeze(freeze: Iterable[str] | None) -> frozenset[str]:
    """Validate a freeze set: group names, or ``salary:job<k>`` to freeze one job's salary draw only."""
    out = frozenset(freeze or ())
    for name in out:
        if name in GROUPS:
            continue
        if name.startswith("salary:job") and name[len("salary:job"):].isdigit():
            continue
        raise ValueError(f"unknown freeze group {name!r}; use one of {GROUPS} or 'salary:job<k>'")
    return out


def is_frozen(freeze: frozenset[str], group: str) -> bool:
    return group in freeze
