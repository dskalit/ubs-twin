"""Plan 04 §4/§5 noise rule: paired-bootstrap standard error, below 2 SE counts as 0."""

from __future__ import annotations

import numpy as np

from fintwin.analysis.noise import SE_FACTOR, bootstrap_indices, sd_reduction


def test_bootstrap_indices_are_deterministic_and_seeded():
    a, b = bootstrap_indices(0, 500), bootstrap_indices(0, 500)
    assert a.shape == (200, 500) and (a == b).all() and a.min() >= 0 and a.max() < 500
    assert not (bootstrap_indices(1, 500) == a).all()


def test_clear_reduction_is_measurable():
    z = np.random.default_rng(0).standard_normal(2000)
    red = sd_reduction(3.0 * z + 0.0, 2.0 * z, bootstrap_indices(0, 2000))
    assert red.raw > 0.9 and red.measurable and red.value == red.raw and red.raw >= SE_FACTOR * red.se


def test_noise_is_reported_as_zero():
    rng = np.random.default_rng(1)
    big, tiny = rng.standard_normal(1000), rng.standard_normal(1000)
    full, other = 10 * big + 0.1 * tiny, 10 * big  # removing 0.1*tiny changes the sd by far less than the noise
    red = sd_reduction(full, other, bootstrap_indices(0, 1000))
    assert not red.measurable and red.value == 0.0


def test_negative_raw_reduction_is_zero():
    z = np.random.default_rng(2).standard_normal(1000)
    red = sd_reduction(z, 2 * z, bootstrap_indices(0, 1000))
    assert red.raw < 0 and red.value == 0.0 and not red.measurable
