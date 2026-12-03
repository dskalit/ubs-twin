"""Confidence as aleatory share of the 12-month net-flow variance (plan 01 §8)."""

from __future__ import annotations

import numpy as np
import pytest

from fintwin.profile.confidence import category_moments, compute_confidence, variance_split
from fintwin.profile.posterior import NIG, BetaBernoulli, CategoryPosterior
from fintwin.rng import named_stream

WEAK = NIG(mu=0.0, kappa=1e-6, alpha=3.0, beta=2 * 100.0**2)


def stream_post(n: int, sign: int = -1, name: str = "x") -> CategoryPosterior:
    x = np.random.default_rng(n).normal(500.0, 100.0, n)
    return CategoryPosterior(name, sign, "stream", stream=WEAK.update(x))


@pytest.mark.parametrize("n,expected", [(3, 0.2), (12, 0.5), (24, 2 / 3)])
def test_weak_prior_stream_gives_n_over_n_plus_12(n, expected):
    split, _ = variance_split([stream_post(n)], seed=0, draws=200_000, cap_z=3.09, horizon=12)
    assert split.confidence == pytest.approx(expected, abs=0.02)


def test_confidence_rises_with_data():
    values = [compute_confidence([stream_post(n)], 0, 20_000, 3.09).overall for n in (3, 6, 12, 24, 60)]
    assert values == sorted(values) and values[0] < 0.3 < 0.6 < values[-1]


def test_projection_after_six_months_exceeds_current():
    for n in (3, 12, 24):
        conf = compute_confidence([stream_post(n)], 0, 20_000, 3.09)
        assert conf.projected_overall_after_6_more_months > conf.overall
    event = CategoryPosterior("bonus", 1, "event", occurrence=BetaBernoulli(1.0, 11.0),
                              size=NIG(8.0, 2.0, 3.0, 0.5), eligible_months=(12,))
    conf = compute_confidence([stream_post(12), event], 0, 20_000, 3.09)
    assert conf.projected_overall_after_6_more_months > conf.overall


def test_projection_never_below_current_even_with_many_data():
    conf = compute_confidence([stream_post(60)], 3, 500, 3.09)  # noisy draws
    assert conf.projected_overall_after_6_more_months >= conf.overall


def test_event_size_cap_is_applied():
    wide = NIG(mu=7.0, kappa=5.0, alpha=3.0, beta=20.0)  # sigma_bar^2 = 10: very heavy right tail
    post = CategoryPosterior("bonus", 1, "event", occurrence=BetaBernoulli(2.0, 10.0), size=wide, eligible_months=(12,))
    args = (50_000, 12)
    capped, _ = category_moments(post, named_stream(0, "profile.confidence"), args[0], 3.09, args[1])
    tight, _ = category_moments(post, named_stream(0, "profile.confidence"), args[0], 0.5, args[1])
    loose, _ = category_moments(post, named_stream(0, "profile.confidence"), args[0], 60.0, args[1])
    assert tight.mean() < capped.mean() < loose.mean()
    assert capped.max() <= np.exp(wide.size_cap_log(3.09)) + 1e-6  # p <= 1, one eligible month
    assert tight.max() <= np.exp(wide.size_cap_log(0.5)) + 1e-6


def test_signs_and_directions():
    income = stream_post(24, sign=1, name="income")
    cost = stream_post(24, sign=-1, name="cost")
    conf = compute_confidence([income, cost], 0, 20_000, 3.09)
    assert abs(conf.net_flow_mean_chf) < 200  # roughly cancels
    assert conf.net_flow_ci90_chf[0] < conf.net_flow_mean_chf < conf.net_flow_ci90_chf[1]
    assert set(conf.by_category) == {"income", "cost"} and 0 < conf.overall <= 1


def test_deterministic_and_seed_sensitive():
    a = compute_confidence([stream_post(12)], 0, 4000, 3.09)
    assert a == compute_confidence([stream_post(12)], 0, 4000, 3.09)
    assert a != compute_confidence([stream_post(12)], 1, 4000, 3.09)
