"""Series and summary metrics of one branch (plan 04 §2).

All quantiles use ``numpy.percentile(..., method="linear")`` over paths; keys are ``p<q>``.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from fintwin.engine.request import BALANCES
from fintwin.engine.simulate import BranchRun
from fintwin.explain.trace import r2


def qkey(q: int) -> str:
    return f"p{q}"


def quantile_values(x: np.ndarray, qs: tuple[int, ...]) -> dict[str, float]:
    """Quantiles of a ``(N,)`` array, rounded to 2 decimals."""
    pct = np.percentile(x, list(qs), method="linear")
    return {qkey(q): r2(v) for q, v in zip(qs, pct, strict=True)}


def quantile_mc_se(x: np.ndarray, qs: tuple[int, ...]) -> dict[str, float]:
    """Monte Carlo standard error of the sample quantiles of a ``(N,)`` array (plan 04 §2), no extra runs.

    Distribution-free, from order statistics: ``j± = N q ± 1.96 sqrt(N q (1 - q))`` (1-based ranks, lower rank
    rounded down and upper rank up, both clipped to [1, N]) and ``se = (x_(j+) - x_(j-)) / (2 * 1.96)``.
    """
    n = len(x)
    xs = np.sort(x)
    q = np.asarray(qs, dtype=float) / 100.0
    half = 1.96 * np.sqrt(n * q * (1.0 - q))
    lo = np.clip(np.floor(n * q - half), 1, n).astype(int)
    hi = np.clip(np.ceil(n * q + half), 1, n).astype(int)
    se = (xs[hi - 1] - xs[lo - 1]) / (2.0 * 1.96)
    return {qkey(k): r2(v) for k, v in zip(qs, se, strict=True)}


def quantile_series(x: np.ndarray, points: list[int], qs: tuple[int, ...]) -> dict[str, list[float]]:
    """Quantiles over paths of a ``(N, T)`` array at the month indices ``points``."""
    pct = np.percentile(x[:, points], list(qs), axis=0, method="linear")
    return {qkey(q): [r2(v) for v in row] for q, row in zip(qs, pct, strict=True)}


def output_points(T: int, resolution: str) -> list[int]:
    """Month indices of the output: every month, or (``year``) months with ``t % 12 == 11`` plus the last."""
    if resolution == "month":
        return list(range(T))
    points = [t for t in range(T) if t % 12 == 11]
    if not points or points[-1] != T - 1:
        points.append(T - 1)
    return points


def series_block(run: BranchRun, qs: tuple[int, ...], resolution: str,
                 balances: tuple[str, ...] = BALANCES) -> dict[str, Any]:
    """``months`` plus the quantile series of the requested ``balances`` only (plan 09 §7.4)."""
    points = output_points(run.cash.shape[1], resolution)
    arrays = {"cash": run.cash, "investments": run.investments, "debt": run.debt, "net_worth": run.net_worth,
              "liquid": run.liquid}
    return {"months": [run.months[p] for p in points],
            **{name: quantile_series(arrays[name], points, qs) for name in BALANCES if name in balances}}


def net_worth_end(run: BranchRun) -> np.ndarray:
    """Net worth in the last month, ``(N,)``, nominal CHF."""
    return run.net_worth[:, -1]


def summary_metrics(run: BranchRun, qs: tuple[int, ...]) -> dict[str, Any]:
    """Everything of ``summary`` except ``goals`` and ``delta_vs_baseline``."""
    nw_end = net_worth_end(run)
    real = nw_end / run.price_index[:, -1]
    negative = run.cash < 0
    path_min = run.cash.min(axis=1)
    return {
        "net_worth_end": quantile_values(nw_end, qs),
        "net_worth_end_mc_se": quantile_mc_se(nw_end, qs),
        "net_worth_end_real": quantile_values(real, qs),
        "p_cash_negative_ever": round(float(negative.any(axis=1).mean()), 4),
        "p_cash_negative_end": round(float(negative[:, -1].mean()), 4),
        "median_months_cash_negative": float(np.median(run.tallies["months_cash_negative"])),
        "cash_low_p5": r2(np.percentile(path_min, 5, method="linear")),
    }


def cash_low(run: BranchRun) -> dict[str, Any]:
    """Month of the lowest median cash over the horizon (monthly data, whatever the output resolution) and that
    median (plan 09 §7.3). The first such month when several tie."""
    med = np.percentile(run.cash, 50, axis=0, method="linear")
    t = int(np.argmin(med))
    return {"month": run.months[t], "median_chf": r2(med[t])}


def break_even(run: BranchRun, against: BranchRun) -> dict[str, Any]:
    """First month from which the median over paths of the paired net-worth difference ``run - against`` stays
    at or above 0 until the end of the horizon; ``month`` is null if the end month is still below 0 (plan 09 §7.3)."""
    med = np.percentile(run.net_worth - against.net_worth, 50, axis=0, method="linear")
    below = np.flatnonzero(med < 0)
    if len(below) and below[-1] == len(med) - 1:
        return {"against": against.branch_id, "month": None}
    return {"against": against.branch_id, "month": run.months[int(below[-1]) + 1 if len(below) else 0]}
