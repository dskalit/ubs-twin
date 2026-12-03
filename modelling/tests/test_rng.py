"""Named random streams (plan 03 §6)."""

from __future__ import annotations

import zlib

import numpy as np

from fintwin.rng import named_stream


def test_construction_is_seed_sequence_with_crc32_spawn_key():
    expected = np.random.default_rng(np.random.SeedSequence(entropy=7, spawn_key=(zlib.crc32(b"profile.factors"),)))
    assert (named_stream(7, "profile.factors").standard_normal(8) == expected.standard_normal(8)).all()


def test_streams_are_deterministic_and_distinct():
    a = named_stream(0, "profile.factors").standard_normal(5)
    assert (a == named_stream(0, "profile.factors").standard_normal(5)).all()
    assert not (a == named_stream(0, "profile.confidence").standard_normal(5)).all()
    assert not (a == named_stream(1, "profile.factors").standard_normal(5)).all()
