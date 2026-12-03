"""Confidence of the profile (plan 01 §8): the aleatory share of the 12-month net-flow variance.

``Var(F) = Var_theta(E[F | theta])`` (epistemic: what more data about the person could still remove)
``+ E_theta[Var(F | theta)]`` (aleatory: randomness that remains with perfect knowledge). The confidence
is ``aleatory / (aleatory + epistemic)``.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from fintwin.profile.models import Confidence
from fintwin.profile.posterior import CategoryPosterior, capped_lognormal_moments
from fintwin.rng import named_stream

STREAM_NAME = "profile.confidence"


@dataclass(frozen=True)
class VarianceSplit:
    """Epistemic and aleatory variance (CHF^2) of a net flow, plus the draws of ``E[F | theta]``."""

    epistemic: float
    aleatory: float
    expected_flow: np.ndarray  # E[F | theta_s], shape (S,)

    @property
    def confidence(self) -> float:
        """``aleatory / (aleatory + epistemic)``; 1 if both vanish."""
        total = self.aleatory + self.epistemic
        return float(self.aleatory / total) if total > 0 else 1.0


def category_moments(post: CategoryPosterior, rng: np.random.Generator, draws: int, cap_z: float,
                     horizon: int) -> tuple[np.ndarray, np.ndarray]:
    """``(E[F_c | theta_s], Var(F_c | theta_s))`` for ``draws`` parameter sets, ``F_c`` = signed total of
    the category over ``horizon`` months (events: the eligible months of the calendar fall in the window)."""
    if post.model == "stream":
        mu, sigma2 = post.stream.sample(rng, draws)
        return post.sign * horizon * mu, horizon * sigma2
    p = post.occurrence.sample(rng, draws)
    mu, sigma2_bar = post.size.sample_size_params(rng, draws)
    first, second = capped_lognormal_moments(mu, sigma2_bar**0.5, post.size.size_cap_log(cap_z))
    months = len(post.eligible_months) * horizon / 12.0
    return post.sign * months * p * first, months * (p * second - (p * first) ** 2)


def variance_split(posts: list[CategoryPosterior], seed: int, draws: int, cap_z: float,
                   horizon: int) -> tuple[VarianceSplit, dict[str, VarianceSplit]]:
    """Total and per-category split from the same draws (stream ``profile.confidence``, categories in
    the given order)."""
    rng = named_stream(seed, STREAM_NAME)
    flow = np.zeros(draws)
    var = np.zeros(draws)
    parts: dict[str, VarianceSplit] = {}
    for post in posts:
        e, v = category_moments(post, rng, draws, cap_z, horizon)
        parts[post.category] = VarianceSplit(float(e.var()), float(v.mean()), e)
        flow += e
        var += v
    return VarianceSplit(float(flow.var()), float(var.mean()), flow), parts


def compute_confidence(posts: list[CategoryPosterior], seed: int, draws: int, cap_z: float, horizon: int = 12,
                       projection_months: int = 6) -> Confidence:
    """The ``confidence`` block of the profile (plan 01 §8).

    ``net_flow_*`` are monthly CHF (``E[F | theta] / horizon``); the projection recomputes the split after
    ``projection_months`` more months of expected data with the same random draws.
    """
    total, parts = variance_split(posts, seed, draws, cap_z, horizon)
    projected, _ = variance_split([p.after_more_months(projection_months) for p in posts], seed, draws, cap_z, horizon)
    monthly = total.expected_flow / horizon
    lo, hi = (float(q) for q in np.quantile(monthly, [0.05, 0.95]))
    return Confidence(
        overall=total.confidence, by_category={name: part.confidence for name, part in parts.items()},
        net_flow_mean_chf=float(monthly.mean()), net_flow_ci90_chf=[lo, hi],
        projected_overall_after_6_more_months=max(projected.confidence, total.confidence))
