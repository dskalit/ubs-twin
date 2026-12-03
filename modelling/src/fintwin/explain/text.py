"""Deterministic English sentence templates filled with result numbers (plan 04 §7.3).

The frontend may translate them. No LLM output is ever placed in the result: every number comes from the
engine and is formatted by :func:`chf` / :func:`pct`.
"""

from __future__ import annotations

import math


def noise_step(mc_se: float | None) -> float:
    """Largest power of 10 not above the Monte Carlo standard error (0 when there is none or it is below 1)."""
    if mc_se is None or not mc_se >= 1.0:
        return 0.0
    step = 10.0 ** math.floor(math.log10(mc_se))
    return step / 10.0 if step > mc_se else step  # guard against log10 rounding up


def amount(value: float, mc_se: float | None = None) -> str:
    """``12,300``: thousands separator ``,``, rounded to 100 for amounts of 10,000 or more, else to 10; with
    ``mc_se`` (Monte Carlo standard error) at least to the largest power of 10 not above it (plan 04 §7.3)."""
    step = max(100.0 if abs(value) >= 10_000 else 10.0, noise_step(mc_se))
    rounded = int(math.floor(abs(value) / step + 0.5) * step)
    sign = "-" if value < 0 and rounded != 0 else ""
    return f"{sign}{rounded:,}"


def chf(value: float, mc_se: float | None = None) -> str:
    """``CHF 12,300`` (see :func:`amount`)."""
    return f"CHF {amount(value, mc_se)}"


def pct(fraction: float) -> str:
    """Whole percent; never exactly 0 or 100: a share that rounds to 0 % reads ``<1`` and one that rounds to
    100 % reads ``>99``, so that no number claims a certainty the simulation cannot support."""
    whole = int(math.floor(fraction * 100.0 + 0.5))
    if whole <= 0:
        return "<1"
    if whole >= 100:
        return ">99"
    return str(whole)


def headline(end_month: str, p50: float, p5: float, p95: float, median_mc_se: float | None = None) -> str:
    """All three quantiles are rounded with the median's Monte Carlo standard error (plan 04 §7.3)."""
    return (f"Median net worth in {end_month}: {chf(p50, median_mc_se)} (90 % of simulated futures between "
            f"{chf(p5, median_mc_se)} and {chf(p95, median_mc_se)}).")


def funding_gap_sentence(share: float, median_among: float) -> str:
    return (f"In {pct(share)} % of simulated futures some spending could not be financed within the credit "
            f"limit (a funding gap, e.g. family support or a study loan, counted as debt): median "
            f"{chf(median_among)} among those futures.")


def goal_line(name: str, month: str, probability: float | None, in_horizon: bool, before_start: bool = False) -> str:
    if probability is not None and in_horizon:
        return f"Chance of reaching '{name}' by {month}: {pct(probability)} %."
    if before_start:
        return f"'{name}' ({month}) is before the start of this simulation."
    return f"'{name}' ({month}) is after the end of this simulation."


def conflict_line(goal_name: str, month: str, p: float, p_reference: float, reference_label: str) -> str:
    """One goal whose chance is clearly lower on this path than on the comparison branch (plan 09 §7.2). The
    gap in points is the difference of the rounded whole percents, so the three numbers always agree."""
    points = int(math.floor(p_reference * 100.0 + 0.5)) - int(math.floor(p * 100.0 + 0.5))
    return (f"'{goal_name}' by {month}: chance {pct(p)} % on this path vs {pct(p_reference)} % on "
            f"'{reference_label}' ({points} points lower).")


def comparison(median_difference: float, p_better: float) -> str:
    return (f"Compared with changing nothing: median difference {chf(median_difference)}; better in "
            f"{pct(p_better)} % of futures.")


def comparison_reference(reference_label: str, median_difference: float, p_better: float) -> str:
    return (f"Compared with '{reference_label}': median difference {chf(median_difference)}; better in "
            f"{pct(p_better)} % of futures.")


def uncertainty(group_label: str, share: float) -> str:
    return f"Largest source of uncertainty: {group_label} ({pct(share)} %)."
