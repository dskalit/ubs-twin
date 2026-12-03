"""The two non-neural layers, built from the same history windows the encoder sees.

aggregate_features    the plan's "naive baseline (raw aggregate stats)": per-category
                      monthly mean, spread and count, plus net monthly flow.
interpretable layer   the plan's fallback: recency-weighted monthly amounts, each pulled
                      toward the population value in proportion to how little of the
                      person's own data there is. No training. The pull is the
                      overview's "progressive personalisation" made explicit:
                      personal_share says how much of a field is the person's own data.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import config
from .data import EventStore


def aggregate_features(store: EventStore, pids, end_month: int, n_months: int) -> pd.DataFrame:
    tok = store.tokenizer
    cols = [tok.category_id(c) for c in tok.categories]
    rows = []
    for pid in pids:
        sums = store.monthly_sums(pid, end_month, n_months)[:, cols]
        counts = store.monthly_sums(pid, end_month, n_months, counts=True)[:, cols]
        net = sums.sum(axis=1)
        rows.append(np.concatenate([sums.mean(0), sums.std(0), counts.mean(0), [net.mean(), net.std()]]))
    names = ([f"{c}_mean_chf" for c in tok.categories] + [f"{c}_sd_chf" for c in tok.categories]
             + [f"{c}_per_month" for c in tok.categories] + ["net_mean_chf", "net_sd_chf"])
    return pd.DataFrame(rows, index=list(pids), columns=names)


def group_series(store: EventStore, pid: str, end_month: int, n_months: int, group: str) -> np.ndarray:
    """Monthly CHF (positive) of one category group, oldest month first."""
    cols = [store.tokenizer.category_id(c) for c in config.CATEGORY_GROUPS[group]]
    return np.abs(store.monthly_sums(pid, end_month, n_months)[:, cols].sum(axis=1))


@dataclass(frozen=True)
class Prior:
    """Population value of one monthly amount, and how much people differ from it."""
    mean: float         # population average monthly CHF
    within_var: float   # month-to-month variance inside one person
    between_var: float  # variance of long-run monthly levels across people

    @property
    def prior_months(self) -> float:
        """How many months of a person's own data weigh as much as the population prior."""
        return math.inf if self.between_var <= 0 else self.within_var / self.between_var


def fit_priors(store: EventStore, pids, end_month: int, n_months: int = 12) -> dict[str, Prior]:
    """Method-of-moments variance components per category group, over the given profiles."""
    priors = {}
    for group in config.CATEGORY_GROUPS:
        m = np.stack([group_series(store, p, end_month, n_months, group) for p in pids])
        within = float(m.var(axis=1, ddof=1).mean())
        between = max(float(m.mean(axis=1).var(ddof=1)) - within / n_months, 0.0)
        priors[group] = Prior(float(m.mean()), within, between)
    return priors


def recency_weights(n_months: int, half_life: float = config.RECENCY_HALF_LIFE_MONTHS) -> np.ndarray:
    """Oldest month first; the latest month has weight 1."""
    return 0.5 ** (np.arange(n_months - 1, -1, -1, dtype=float) / half_life)


def estimate_level(values: np.ndarray, prior: Prior, half_life: float = config.RECENCY_HALF_LIFE_MONTHS) -> dict:
    """Recency-weighted monthly level, shrunk toward the population mean.

    personal_share = n / (n + prior_months), with n the effective number of months
    after recency weighting. Confidence is the probability that the person's long-run
    level lies within ±CONFIDENCE_TOLERANCE of the shown value, using their own
    month-to-month spread for the uncertainty.
    """
    w = recency_weights(len(values), half_life)
    w = w / w.sum()
    own = float(w @ values)
    n_eff = float(1.0 / np.sum(w ** 2))
    spread = float(w @ (values - own) ** 2) * n_eff / (n_eff - 1) if n_eff > 1 else prior.within_var
    share = 0.0 if math.isinf(prior.prior_months) else n_eff / (n_eff + prior.prior_months)
    value = share * own + (1 - share) * prior.mean
    sd = math.sqrt(share * spread / n_eff)
    confidence = 1.0 if sd == 0 else math.erf(config.CONFIDENCE_TOLERANCE * abs(value) / (sd * math.sqrt(2)))
    return {"value": value, "own_mean": own, "population_mean": prior.mean, "personal_share": share,
            "effective_months": n_eff, "posterior_sd": sd, "confidence": confidence}


def one_off_events(store: EventStore, pids, end_month: int, n_months: int = 12) -> dict[str, dict]:
    """Events per year and median CHF for each one-off category, pooled over pids."""
    out = {}
    for category in config.ONE_OFF_CATEGORIES:
        cid = store.tokenizer.category_id(category)
        count, amounts = 0, []
        for pid in pids:
            w = store.window(pid, end_month, n_months)
            hit = w["category"] == cid
            count += int(hit.sum())
            amounts.extend(np.abs(w["amount_chf"][hit]).tolist())
        out[category] = {"per_year": count / len(pids) * 12 / n_months,
                         "median_chf": float(np.median(amounts)) if amounts else None}
    return out
