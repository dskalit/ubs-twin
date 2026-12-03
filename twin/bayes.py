"""Conjugate Bayesian building blocks for the Financial Twin.

Every learned quantity is one of two kinds:

* A positive monthly amount (income, fixed costs, living costs, the size of a
  shock). We model log(amount) ~ Normal(mu, sigma^2) with a
  Normal-Inverse-Gamma (NIG) posterior on (mu, sigma^2).
* A monthly event probability (an unexpected expense, a trip, a bonus). We
  use a Beta-Bernoulli model.

Priors come from comparable people in the synthetic population (empirical
Bayes). The person's own ledger then updates them. Drawing the parameters once
per simulated path gives epistemic uncertainty (what we do not know about the
person). Drawing monthly values from those parameters gives aleatory variation
(month-to-month randomness).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class NIG:
    """Normal-Inverse-Gamma posterior over (mu, sigma^2) of a Normal variable."""

    mu: float
    kappa: float
    alpha: float
    beta: float

    def update(self, x) -> "NIG":
        x = np.asarray(x, dtype=float)
        n = x.size
        if n == 0:
            return self
        xbar = float(x.mean())
        ss = float(((x - xbar) ** 2).sum())
        kappa = self.kappa + n
        return NIG(
            mu=(self.kappa * self.mu + n * xbar) / kappa,
            kappa=kappa,
            alpha=self.alpha + n / 2,
            beta=self.beta + 0.5 * ss + self.kappa * n * (xbar - self.mu) ** 2 / (2 * kappa),
        )

    def sample(self, rng: np.random.Generator, size: int) -> tuple[np.ndarray, np.ndarray]:
        """Draw (mu, sigma) pairs from the posterior."""
        sigma2 = self.beta / rng.gamma(self.alpha, 1.0, size)  # Inverse-Gamma(alpha, beta)
        mu = rng.normal(self.mu, np.sqrt(sigma2 / self.kappa))
        return mu, np.sqrt(sigma2)

    def point(self) -> tuple[float, float]:
        """Posterior mean of mu and sqrt of the posterior mean of sigma^2."""
        return self.mu, float(np.sqrt(self.beta / (self.alpha - 1)))


@dataclass(frozen=True)
class BetaBernoulli:
    """Beta posterior over a per-month event probability."""

    a: float
    b: float

    def update(self, k: int, n: int) -> "BetaBernoulli":
        return BetaBernoulli(self.a + k, self.b + (n - k))

    def sample(self, rng: np.random.Generator, size: int) -> np.ndarray:
        return rng.beta(self.a, self.b, size)

    @property
    def mean(self) -> float:
        return self.a / (self.a + self.b)


def lognormal_mean(mu, sigma):
    """E[exp(X)] for X ~ Normal(mu, sigma^2)."""
    return np.exp(mu + 0.5 * np.asarray(sigma) ** 2)
