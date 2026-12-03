"""Shock splits and worst-decile drivers (plan 04 §3): answers to "how do paths work out depending on the
shocks" from the tallies of the headline run, without extra simulation."""

from __future__ import annotations

import numpy as np

from fintwin.engine.simulate import BranchRun
from fintwin.explain.templates import DRIVER_ORDER, OUTCOME_TALLIES, SHOCK_LABELS, driver_label
from fintwin.explain.trace import r2, r6


def _split(shock: str, mask: np.ndarray, nw_end: np.ndarray) -> dict | None:
    share = float(mask.mean())
    if share <= 0.0 or share >= 1.0:
        return None
    return {"shock": shock, "label": SHOCK_LABELS[shock], "share_of_paths": round(share, 4),
            "net_worth_end_median_with": r2(np.median(nw_end[mask])),
            "net_worth_end_median_without": r2(np.median(nw_end[~mask]))}


def shock_splits(run: BranchRun) -> list[dict]:
    """``job_loss`` (paths with a job loss) and ``high_unexpected_expenses`` (top quartile of the total of
    unexpected expenses; if that quartile boundary is 0, every path with any unexpected expense). A split is
    omitted when its share is 0 or 1."""
    nw_end = run.net_worth[:, -1]
    out = []
    loss = _split("job_loss", run.tallies["job_loss_occurred"] > 0.5, nw_end)
    if loss:
        out.append(loss)
    unexpected = run.tallies["unexpected_total_chf"]
    threshold = float(np.percentile(unexpected, 75, method="linear"))
    high = _split("high_unexpected_expenses", unexpected >= threshold if threshold > 0 else unexpected > 0, nw_end)
    if high:
        out.append(high)
    return out


def worst_decile_drivers(run: BranchRun) -> list[dict]:
    """For every per-path tally that is an input of the simulation (not an outcome) with non-zero spread: its
    mean in the worst 10 % of paths by end net worth (at least one path; ties broken by path index) against
    the other 90 %."""
    nw_end = run.net_worth[:, -1]
    n = len(nw_end)
    k = max(1, round(0.1 * n))
    worst = np.zeros(n, dtype=bool)
    worst[np.argsort(nw_end, kind="stable")[:k]] = True
    if worst.all():
        return []
    keys = [k_ for k_ in DRIVER_ORDER if k_ in run.tallies]
    keys += sorted(k_ for k_ in run.tallies if k_ not in DRIVER_ORDER and k_ not in OUTCOME_TALLIES)
    out = []
    for key in keys:
        x = np.asarray(run.tallies[key], dtype=float)
        if not float(np.std(x)) > 0:
            continue
        label, unit = driver_label(key)
        digits = r2 if unit == "CHF" else r6
        out.append({"driver": key, "label": label, "unit": unit, "worst_10_mean": digits(x[worst].mean()),
                    "other_90_mean": digits(x[~worst].mean())})
    return out
