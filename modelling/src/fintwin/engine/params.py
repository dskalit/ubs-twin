"""Drawing the parameters of one run: the Bayesian layer of the Monte Carlo (plan 03 §1, §6).

For every path first the *parameters* are drawn (habits from the NIG / Beta posteriors, the salary quality
``z``, planned-change multipliers, macro paths), then the monthly randomness is drawn given them. Freezing a
group replaces its draws by central values (plan 03 §6 "Freezing").
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np

from fintwin.engine.streams import StreamFactory
from fintwin.engine.timeline import Timeline
from fintwin.profile.models import Category, Profile


@dataclass
class StreamPar:
    mu: np.ndarray  # (N,) mean of the monthly amount
    sigma: np.ndarray  # (N,) month-to-month sd


@dataclass
class EventPar:
    p: np.ndarray  # (N,) occurrence probability per eligible month
    mu: np.ndarray  # (N,) location of ln(size)
    sbar: float  # fixed sd of ln(size) (posterior mean, plan 01 §5)
    cap: float  # cap on a size (CHF)
    eligible: frozenset[int]  # calendar months (1-12)
    mean_log_size: float  # posterior mean location (for the frozen expectation)


@dataclass
class DrawnParams:
    stream: dict[str, StreamPar]
    event: dict[str, EventPar]
    salary_z: dict[str, np.ndarray]
    planned: dict[int, np.ndarray]
    inflation: np.ndarray  # (N, years) annual rates
    wage: np.ndarray  # (N, years)


def _sigma_bar2(beta: float, alpha: float) -> float:
    return beta / max(alpha - 1.0, 0.5)


def draw_stream(cat: Category, factory: StreamFactory, frozen: bool) -> StreamPar:
    post = cat.stream.posterior
    n = factory.n_paths
    rng = factory.rng(f"params/{cat.category}")
    g = rng.gamma(post.alpha, size=n)
    z = rng.standard_normal(n)
    if frozen:
        return StreamPar(np.full(n, post.mu), np.full(n, math.sqrt(_sigma_bar2(post.beta, post.alpha))))
    sigma2 = post.beta / g
    return StreamPar(post.mu + np.sqrt(sigma2 / post.kappa) * z, np.sqrt(sigma2))


def draw_event(cat: Category, factory: StreamFactory, frozen: bool, cap_z: float) -> EventPar:
    ev = cat.event
    n = factory.n_paths
    rng = factory.rng(f"params/{cat.category}")
    p = rng.beta(ev.occurrence_posterior.a, ev.occurrence_posterior.b, size=n)
    z = rng.standard_normal(n)
    sp = ev.size_posterior
    sbar = math.sqrt(_sigma_bar2(sp.beta, sp.alpha))
    cap = math.exp(sp.mu + cap_z * sbar * math.sqrt(1.0 + 1.0 / sp.kappa))
    if frozen:
        p = np.full(n, ev.occurrence_posterior.a / (ev.occurrence_posterior.a + ev.occurrence_posterior.b))
        mu = np.full(n, sp.mu)
    else:
        mu = sp.mu + sbar / math.sqrt(sp.kappa) * z
    return EventPar(p, mu, sbar, cap, frozenset(ev.eligible_months), sp.mu)


def draw_params(profile: Profile, timeline: Timeline, factory: StreamFactory, freeze: frozenset[str],
                salary_override: Mapping[str, float], cap_z: float) -> DrawnParams:
    """All parameter draws of a run. Streams are always drawn (so freezing never shifts other draws)."""
    n, T = factory.n_paths, timeline.T
    frozen_habits = "habits" in freeze
    stream, event = {}, {}
    for cat in profile.categories:
        if cat.model == "stream" and cat.stream is not None:
            stream[cat.category] = draw_stream(cat, factory, frozen_habits)
        elif cat.model == "event" and cat.event is not None:
            event[cat.category] = draw_event(cat, factory, frozen_habits, cap_z)
    years = (T - 1) // 12 + 1
    z_infl = factory.normal("macro/inflation", (n, years))
    z_wage = factory.normal("macro/wage", (n, years))
    m = timeline.macro
    if "macro" in freeze:
        z_infl, z_wage = np.zeros((n, years)), np.zeros((n, years))
    salary_z = {}
    for slot in timeline.job_slots:
        z = factory.normal(f"salary/{slot}")
        if "salary" in freeze or f"salary:{slot}" in freeze:
            z = np.zeros(n)
        if slot in salary_override:
            z = np.full(n, float(salary_override[slot]))
        salary_z[slot] = z
    planned = {}
    for spec in timeline.planned:
        z = factory.normal(f"planned/{spec.index}")
        base = 1.0 + spec.change_pct / 100.0
        planned[spec.index] = np.full(n, base) if frozen_habits else base + spec.sd * z
    return DrawnParams(stream, event, salary_z, planned, m.inflation_mean + m.inflation_sd * z_infl,
                       m.wage_mean + m.wage_sd * z_wage)
