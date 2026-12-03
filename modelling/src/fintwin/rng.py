"""Named random streams (plan 03 §6), shared by the profile builder and the scenario engine."""

from __future__ import annotations

import zlib

import numpy as np


def named_stream(seed: int, name: str) -> np.random.Generator:
    """``default_rng(SeedSequence(entropy=seed, spawn_key=(crc32(name),)))``.

    The same ``(seed, name)`` always gives the same draws; different names give independent streams.
    """
    sequence = np.random.SeedSequence(entropy=seed, spawn_key=(zlib.crc32(name.encode()),))
    return np.random.default_rng(sequence)
