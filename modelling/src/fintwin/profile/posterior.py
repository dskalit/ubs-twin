"""Conjugate posteriors (plan 01 §5): Normal-Inverse-Gamma and Beta-Bernoulli.

Both classes are immutable; ``update`` returns a new object. Randomness only through a generator the
caller passes in (named streams, :func:`named_stream`).
"""

from __future__ import annotations

import math
import zlib
from dataclasses import dataclass

import numpy as np
from scipy import stats
from scipy.special import ndtr


def named_stream(seed: int, name: str) -> np.random.Generator:
    """Named random stream of plan 03 §6: ``default_rng(SeedSequence(seed, spawn_key=(crc32(name),)))``."""
    sequence = np.random.SeedSequence(entropy=seed, spawn_key=(zlib.crc32(name.encode()),))
    return np.random.default_rng(sequence)


@dataclass(frozen=True)
class NIG:
    """Normal-Inverse-Gamma ``(mu, kappa, alpha, beta)`` on a mean and a variance.

    ``mu`` is the location (CHF/month for streams, ln(CHF) for event sizes); the mean of ``sigma^2`` is
    ``beta / (alpha - 1)``.
    """

    mu: float
    kappa: float
    alpha: float
    beta: float

    def update_stats(self, n: int, mean: float, ss: float) -> NIG:
        """Update with ``n`` observations of mean ``mean`` and sum of squares ``ss = sum((x - mean)^2)``."""
        if n <= 0:
            return self
        kappa_n = self.kappa + n
        return NIG(
            mu=(self.kappa * self.mu + n * mean) / kappa_n,
            kappa=kappa_n,
            alpha=self.alpha + n / 2.0,
            beta=self.beta + ss / 2.0 + self.kappa * n * (mean - self.mu) ** 2 / (2.0 * kappa_n),
        )

    def update(self, x: np.ndarray | list[float]) -> NIG:
        """Update with the observations ``x``."""
        arr = np.asarray(x, dtype=float)
        if arr.size == 0:
            return self
        mean = float(arr.mean())
        return self.update_stats(int(arr.size), mean, float(((arr - mean) ** 2).sum()))

    # -- summaries ---------------------------------------------------------------------------

    @property
    def mean(self) -> float:
        """Posterior mean of the location, ``mu``."""
        return self.mu

    @property
    def sigma2_mean(self) -> float:
        """Posterior mean of the variance, ``beta / (alpha - 1)`` (needs ``alpha > 1``)."""
        return self.beta / (self.alpha - 1.0)

    @property
    def noise_sd(self) -> float:
        """Typical month-to-month deviation, ``sqrt(beta / (alpha - 1))``."""
        return math.sqrt(self.sigma2_mean)

    def ci90(self) -> tuple[float, float]:
        """90 % credible interval of the location: ``mu +- t(0.95, 2 alpha) sqrt(beta / (alpha kappa))``."""
        half = float(stats.t.ppf(0.95, 2.0 * self.alpha)) * math.sqrt(self.beta / (self.alpha * self.kappa))
        return self.mu - half, self.mu + half

    def prior_weight(self, prior: NIG) -> float:
        """Share of the posterior location that still comes from the prior, ``kappa0 / kappa_n``."""
        return min(1.0, prior.kappa / self.kappa)

    # -- sampling ----------------------------------------------------------------------------

    def sample(self, rng: np.random.Generator, size: int) -> tuple[np.ndarray, np.ndarray]:
        """Draw ``size`` parameter sets ``(mu, sigma2)``: ``sigma2 = beta / Gamma(alpha, 1)``,
        ``mu ~ Normal(mu_n, sigma2 / kappa_n)``. Student-t tails, finite variance."""
        sigma2 = self.beta / rng.gamma(self.alpha, 1.0, size)
        mu = self.mu + np.sqrt(sigma2 / self.kappa) * rng.standard_normal(size)
        return mu, sigma2

    def sample_size_params(self, rng: np.random.Generator, size: int) -> tuple[np.ndarray, float]:
        """Event-size draws (plan 01 §5, tail control): ``sigma^2`` is fixed at its posterior mean and only
        ``mu ~ Normal(mu_n, sigma_bar^2 / kappa_n)`` is drawn. Returns ``(mu, sigma_bar2)``."""
        sigma2 = self.sigma2_mean
        return self.mu + math.sqrt(sigma2 / self.kappa) * rng.standard_normal(size), sigma2

    def size_cap_log(self, cap_z: float) -> float:
        """``ln`` of the cap of a simulated event size: ``mu_n + z * sigma_bar * sqrt(1 + 1/kappa_n)``."""
        return self.mu + cap_z * self.noise_sd * math.sqrt(1.0 + 1.0 / self.kappa)

    def size_median(self) -> float:
        """Median event size, ``exp(mu_n)`` (the NIG is on ``ln(size)``)."""
        return math.exp(self.mu)

    def size_mean(self) -> float:
        """Mean event size, ``exp(mu_n + beta_n / (2 (alpha_n - 1)))``."""
        return math.exp(self.mu + self.beta / (2.0 * (self.alpha - 1.0)))

    def with_pseudo_observations(self, k: float) -> NIG:
        """Add ``k`` (possibly fractional) pseudo-observations at the posterior mean (plan 01 §8.4):
        ``kappa + k``, ``alpha + k/2``, ``beta + (k/2) * beta / (alpha - 1)``. Keeps ``E[sigma^2]`` and ``mu``."""
        if k <= 0:
            return self
        return NIG(self.mu, self.kappa + k, self.alpha + k / 2.0, self.beta + (k / 2.0) * self.sigma2_mean)


@dataclass(frozen=True)
class BetaBernoulli:
    """Beta posterior of an occurrence probability per eligible month."""

    a: float
    b: float

    def update(self, k: float, n: float) -> BetaBernoulli:
        """``k`` occurrences in ``n`` eligible months: ``(a + k, b + n - k)``."""
        return BetaBernoulli(self.a + k, self.b + n - k)

    @property
    def mean(self) -> float:
        """Posterior mean probability ``a / (a + b)``."""
        return self.a / (self.a + self.b)

    @property
    def strength(self) -> float:
        """Pseudo-months ``a + b``."""
        return self.a + self.b

    def ci90(self) -> tuple[float, float]:
        """90 % credible interval from the Beta quantiles."""
        lo, hi = stats.beta.ppf([0.05, 0.95], self.a, self.b)
        return float(lo), float(hi)

    def sample(self, rng: np.random.Generator, size: int) -> np.ndarray:
        """Draw ``size`` probabilities."""
        return rng.beta(self.a, self.b, size)

    def with_pseudo_months(self, months: float) -> BetaBernoulli:
        """Add ``months`` pseudo eligible months at the posterior mean rate (plan 01 §8.4)."""
        return BetaBernoulli(self.a + months * self.mean, self.b + months * (1.0 - self.mean))


def capped_lognormal_moments(mu: np.ndarray, sigma: float, cap_log: float) -> tuple[np.ndarray, np.ndarray]:
    """``E[S]`` and ``E[S^2]`` of ``S = min(exp(Y), exp(cap_log))``, ``Y ~ Normal(mu, sigma^2)``.

    ``mu`` may be an array (one per posterior draw); ``sigma`` and the cap are scalars. Closed form:
    ``E[S] = exp(mu + s^2/2) Phi((c - mu - s^2)/s) + C (1 - Phi((c - mu)/s))`` and likewise for ``S^2``.
    """
    cap = math.exp(cap_log)
    sigma = max(sigma, 1e-12)
    tail = 1.0 - ndtr((cap_log - mu) / sigma)
    first = np.exp(mu + sigma**2 / 2.0) * ndtr((cap_log - mu - sigma**2) / sigma) + cap * tail
    second = np.exp(2.0 * mu + 2.0 * sigma**2) * ndtr((cap_log - mu - 2.0 * sigma**2) / sigma) + cap**2 * tail
    return first, second


@dataclass(frozen=True)
class CategoryPosterior:
    """Posterior of one model category: a NIG for a stream, or occurrence Beta + size NIG for an event."""

    category: str
    sign: int  # +1 inflow, -1 outflow
    model: str  # "stream" | "event"
    stream: NIG | None = None
    occurrence: BetaBernoulli | None = None
    size: NIG | None = None
    eligible_months: tuple[int, ...] = ()

    def after_more_months(self, months: float) -> CategoryPosterior:
        """Expected posterior after ``months`` more months of data (plan 01 §8.4): pseudo-observations at the
        posterior means (streams: ``months`` of them; events: ``months * share_eligible`` eligible months at the
        mean rate, size observations in proportion to the expected occurrences). An approximation."""
        if self.model == "stream":
            return CategoryPosterior(self.category, self.sign, "stream", stream=self.stream.with_pseudo_observations(months))
        assert self.occurrence is not None and self.size is not None
        eligible = months * len(self.eligible_months) / 12.0
        return CategoryPosterior(
            self.category, self.sign, "event", occurrence=self.occurrence.with_pseudo_months(eligible),
            size=self.size.with_pseudo_observations(eligible * self.occurrence.mean),
            eligible_months=self.eligible_months)
