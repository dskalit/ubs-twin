"""Deterministic English sentence templates filled with result numbers (plan 04 §7.3).

The frontend may translate them. No LLM output is ever placed in the result: every number comes from the
engine and is formatted by :func:`chf` / :func:`pct`.
"""

from __future__ import annotations

import math


def amount(value: float) -> str:
    """``12,300``: thousands separator ``,``, rounded to 100 for amounts of 10,000 or more, else to 10."""
    step = 100.0 if abs(value) >= 10_000 else 10.0
    rounded = int(math.floor(abs(value) / step + 0.5) * step)
    sign = "-" if value < 0 and rounded != 0 else ""
    return f"{sign}{rounded:,}"


def chf(value: float) -> str:
    """``CHF 12,300`` (see :func:`amount`)."""
    return f"CHF {amount(value)}"


def pct(fraction: float) -> str:
    """Whole percent; a non-zero share below 0.5 % reads ``<1`` and a share above 99.5 % but not 1 reads
    ``>99``, so that a rounded number never claims certainty the simulation cannot support."""
    whole = int(math.floor(fraction * 100.0 + 0.5))
    if whole == 0 and fraction > 0:
        return "<1"
    if whole == 100 and fraction < 1:
        return ">99"
    return str(whole)


def headline(end_month: str, p50: float, p5: float, p95: float) -> str:
    return (f"Median net worth in {end_month}: {chf(p50)} (90 % of simulated futures between {chf(p5)} "
            f"and {chf(p95)}).")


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


def comparison(median_difference: float, p_better: float) -> str:
    return (f"Compared with changing nothing: median difference {chf(median_difference)}; better in "
            f"{pct(p_better)} % of futures.")


def uncertainty(group_label: str, share: float) -> str:
    return f"Largest source of uncertainty: {group_label} ({pct(share)} %)."
