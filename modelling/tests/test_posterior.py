"""NIG and Beta-Bernoulli updates and sampling (plan 01 §5)."""

from __future__ import annotations

import math

import numpy as np
import pytest
from scipy import stats

from fintwin.profile.posterior import (
    NIG,
    BetaBernoulli,
    CategoryPosterior,
    capped_lognormal_moments,
    named_stream,
)


def test_nig_update_matches_hand_computation():
    # x = 1, 2, 3: n = 3, mean = 2, SS = 2; prior (0, 1, 1, 1)
    post = NIG(0.0, 1.0, 1.0, 1.0).update([1.0, 2.0, 3.0])
    assert post.kappa == pytest.approx(4.0)
    assert post.mu == pytest.approx(1.5)  # (1*0 + 3*2) / 4
    assert post.alpha == pytest.approx(2.5)  # 1 + 3/2
    assert post.beta == pytest.approx(1 + 2 / 2 + 1 * 3 * (2 - 0) ** 2 / (2 * 4))  # 3.5


def test_nig_update_is_sequential_and_empty_update_is_identity():
    prior = NIG(10.0, 2.0, 3.0, 5.0)
    x = np.array([8.0, 12.0, 11.0, 9.0, 15.0])
    batch = prior.update(x)
    one_by_one = prior
    for value in x:
        one_by_one = one_by_one.update([value])
    for a, b in zip((batch.mu, batch.kappa, batch.alpha, batch.beta),
                    (one_by_one.mu, one_by_one.kappa, one_by_one.alpha, one_by_one.beta), strict=True):
        assert a == pytest.approx(b)
    assert prior.update([]) is prior


def test_nig_summaries():
    post = NIG(100.0, 4.0, 3.0, 8.0)
    assert post.noise_sd == pytest.approx(math.sqrt(8.0 / 2.0))
    half = stats.t.ppf(0.95, 6.0) * math.sqrt(8.0 / (3.0 * 4.0))
    lo, hi = post.ci90()
    assert (lo, hi) == pytest.approx((100.0 - half, 100.0 + half))
    assert post.prior_weight(NIG(90.0, 1.0, 3.0, 8.0)) == pytest.approx(0.25)
    assert NIG(6.0, 2.0, 3.0, 1.0).size_median() == pytest.approx(math.exp(6.0))
    assert NIG(6.0, 2.0, 3.0, 1.0).size_mean() == pytest.approx(math.exp(6.0 + 1.0 / (2 * 2.0)))


def test_beta_update_and_summaries():
    post = BetaBernoulli(1.5, 10.5).update(k=3, n=12)
    assert (post.a, post.b) == (4.5, 19.5)
    assert post.mean == pytest.approx(4.5 / 24)
    lo, hi = post.ci90()
    assert lo == pytest.approx(stats.beta.ppf(0.05, 4.5, 19.5)) and hi == pytest.approx(stats.beta.ppf(0.95, 4.5, 19.5))


def test_nig_sampling_matches_analytic_moments():
    nig = NIG(10.0, 5.0, 15.0, 56.0)
    mu, sigma2 = nig.sample(named_stream(0, "test"), 200_000)
    e_sigma2 = 56.0 / 14.0  # beta / (alpha - 1)
    v_sigma2 = 56.0**2 / (14.0**2 * 13.0)  # beta^2 / ((alpha-1)^2 (alpha-2))
    assert mu.mean() == pytest.approx(10.0, rel=0.02)
    assert mu.var() == pytest.approx(e_sigma2 / 5.0, rel=0.02)  # Var(mu) = E[sigma2] / kappa
    assert sigma2.mean() == pytest.approx(e_sigma2, rel=0.02)
    assert sigma2.var() == pytest.approx(v_sigma2, rel=0.05)


def test_event_size_sampling_fixes_sigma():
    nig = NIG(6.0, 4.0, 3.0, 1.0)
    mu, sigma2_bar = nig.sample_size_params(named_stream(1, "size"), 200_000)
    assert sigma2_bar == pytest.approx(0.5)  # beta / (alpha - 1)
    assert mu.mean() == pytest.approx(6.0, rel=0.02)
    assert mu.var() == pytest.approx(0.5 / 4.0, rel=0.02)


def test_size_cap_and_capped_moments():
    nig = NIG(6.0, 4.0, 3.0, 1.0)
    cap_log = nig.size_cap_log(3.09)
    assert cap_log == pytest.approx(6.0 + 3.09 * math.sqrt(0.5) * math.sqrt(1.25))
    mu = np.array([6.0, 7.0])
    sigma = 1.3
    first, second = capped_lognormal_moments(mu, sigma, 8.0)
    draws = np.minimum(np.exp(mu[:, None] + sigma * np.random.default_rng(3).standard_normal((2, 400_000))),
                       math.exp(8.0))
    assert first == pytest.approx(draws.mean(axis=1), rel=0.02)
    assert second == pytest.approx((draws**2).mean(axis=1), rel=0.05)
    uncapped, _ = capped_lognormal_moments(mu, sigma, 50.0)
    assert uncapped == pytest.approx(np.exp(mu + sigma**2 / 2))
    assert (first < uncapped).all()


def test_pseudo_observations_keep_mean_and_expected_variance():
    nig = NIG(50.0, 3.0, 4.0, 90.0)
    more = nig.with_pseudo_observations(6)
    assert (more.mu, more.kappa, more.alpha) == (50.0, 9.0, 7.0)
    assert more.sigma2_mean == pytest.approx(nig.sigma2_mean)
    assert nig.with_pseudo_observations(0) is nig


def test_after_more_months_for_events_uses_eligible_share():
    post = CategoryPosterior("bonus", 1, "event", occurrence=BetaBernoulli(2.0, 10.0), size=NIG(8.0, 2.0, 3.0, 0.5),
                             eligible_months=(12,))
    later = post.after_more_months(6)
    assert later.occurrence.strength == pytest.approx(12.0 + 0.5)  # 6 * 1/12 pseudo-months
    assert later.occurrence.mean == pytest.approx(post.occurrence.mean)


def test_named_streams_are_deterministic_and_distinct():
    a = named_stream(0, "profile.factors").standard_normal(5)
    assert (a == named_stream(0, "profile.factors").standard_normal(5)).all()
    assert not (a == named_stream(0, "profile.confidence").standard_normal(5)).all()
    assert not (a == named_stream(1, "profile.factors").standard_normal(5)).all()
