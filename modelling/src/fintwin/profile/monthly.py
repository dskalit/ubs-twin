"""Monthly aggregation and complete months (plan 01 §3.3)."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from fintwin.profile.categorise import OTHER_EXPENSE, assign_model_categories, category_map
from fintwin.profile.ingest import clean_transactions
from fintwin.profile.models import Warning_


def month_str(idx: int) -> str:
    """Month index ``year * 12 + (month - 1)`` -> ``YYYY-MM``."""
    return f"{idx // 12:04d}-{idx % 12 + 1:02d}"


def month_index(month: str) -> int:
    """``YYYY-MM`` -> month index ``year * 12 + (month - 1)``."""
    return int(month[:4]) * 12 + int(month[5:7]) - 1


@dataclass
class MonthlyData:
    """Complete months of one ledger, ``values[model_category]`` = positive amount per month (CHF).

    Inflows and outflows are stored as positive numbers (direction comes from the category map). A
    category-month whose net total is negative (refunds exceed spending) is floored at 0.
    """

    months: list[str] = field(default_factory=list)  # complete months, contiguous, ascending
    dropped_months: list[str] = field(default_factory=list)
    values: dict[str, np.ndarray] = field(default_factory=dict)
    transactions_used: int = 0
    first_seen_month: str | None = None  # earliest / latest month with any transaction (before trimming)
    last_seen_month: str | None = None

    @property
    def n(self) -> int:
        """Number of complete months."""
        return len(self.months)

    @property
    def as_of_month(self) -> str | None:
        """Last complete month (``None`` if there is none)."""
        return self.months[-1] if self.months else None


def _signs() -> dict[str, int]:
    signs = {s.model_category: s.sign for s in category_map()}
    signs[OTHER_EXPENSE] = -1
    signs["other_income"] = 1
    return signs


def aggregate(ledger: pd.DataFrame, first_day_max: int = 7, last_day_min: int = 24) -> MonthlyData:
    """Sum a categorised ledger per month and model category, keeping complete months only.

    ``ledger`` needs columns ``month_idx`` (int), ``day`` (int), ``amount`` (CHF, signed) and
    ``model_category``. The first month is dropped if its earliest transaction day is above
    ``first_day_max``, the last month if its latest day is below ``last_day_min``. Months inside the range
    without rows count as zero for every category.
    """
    if ledger.empty:
        return MonthlyData()
    midx = ledger["month_idx"].to_numpy()
    day = ledger["day"].to_numpy()
    lo, hi = int(midx.min()), int(midx.max())
    seen = (month_str(lo), month_str(hi))
    dropped: list[int] = []
    if int(day[midx == lo].min()) > first_day_max:
        dropped.append(lo)
        lo += 1
    if hi >= lo and int(day[midx == int(midx.max())].max()) < last_day_min:
        dropped.append(hi)
        hi -= 1
    dropped_months = [month_str(m) for m in sorted(set(dropped))]
    if hi < lo:
        return MonthlyData(dropped_months=dropped_months, first_seen_month=seen[0], last_seen_month=seen[1])
    keep = (midx >= lo) & (midx <= hi)
    n = hi - lo + 1
    signs = _signs()
    values: dict[str, np.ndarray] = {}
    cats = ledger["model_category"].to_numpy()[keep]
    amounts = ledger["amount"].to_numpy()[keep]
    pos = midx[keep] - lo
    for cat in np.unique(cats):
        sel = cats == cat
        total = np.bincount(pos[sel], weights=amounts[sel], minlength=n) * signs[str(cat)]
        values[str(cat)] = np.maximum(total, 0.0)
    return MonthlyData(
        months=[month_str(m) for m in range(lo, hi + 1)], dropped_months=dropped_months, values=values,
        transactions_used=int(keep.sum()), first_seen_month=seen[0], last_seen_month=seen[1])


@dataclass
class Prepared:
    """A raw ledger taken through cleaning, categorisation and aggregation (plan 01 §3)."""

    monthly: MonthlyData
    ledger: pd.DataFrame  # categorised clean ledger (all kept rows, including dropped partial months)
    warnings: list[Warning_]
    other_names: dict[str, list[str]]  # unknown ledger names per other_* category
    as_of_date: str | None


def prepare_ledger(raw: pd.DataFrame, as_of_date: str | None, history_end_month: str | None,
                   first_day_max: int, last_day_min: int) -> Prepared:
    """ingest -> categorise -> monthly for one person."""
    clean = clean_transactions(raw, as_of_date, history_end_month)
    ledger, warnings, names = assign_model_categories(clean.frame)
    data = aggregate(ledger, first_day_max, last_day_min)
    return Prepared(data, ledger, [*clean.warnings, *warnings], names, clean.as_of_date)
