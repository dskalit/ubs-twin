"""Complete-month trimming and aggregation (plan 01 §3.3)."""

from __future__ import annotations

import pandas as pd
import pytest

from fintwin.profile.monthly import aggregate, month_index, month_str


def ledger(rows: list[tuple[str, float, str]]) -> pd.DataFrame:
    """Rows ``(YYYY-MM-DD, amount, model_category)`` -> frame with the columns ``aggregate`` needs."""
    frame = pd.DataFrame(rows, columns=["date", "amount", "model_category"])
    ts = pd.to_datetime(frame["date"])
    frame["month_idx"] = ts.dt.year * 12 + ts.dt.month - 1
    frame["day"] = ts.dt.day
    return frame


def test_month_helpers_round_trip():
    assert month_str(month_index("2026-12")) == "2026-12"
    assert month_index("2026-01") - month_index("2025-12") == 1


def test_partial_first_and_last_month_are_dropped_and_reported():
    data = aggregate(ledger([
        ("2025-01-15", -100, "groceries"), ("2025-01-28", -50, "groceries"),   # first day 15 > 7: dropped
        ("2025-02-02", -80, "groceries"), ("2025-02-27", -20, "groceries"),
        ("2025-03-03", -90, "groceries"), ("2025-03-30", -10, "groceries"),
        ("2025-04-01", -70, "groceries"), ("2025-04-20", -5, "groceries"),     # last day 20 < 24: dropped
    ]))
    assert data.months == ["2025-02", "2025-03"]
    assert data.dropped_months == ["2025-01", "2025-04"]
    assert data.as_of_month == "2025-03"
    assert data.values["groceries"].tolist() == [100.0, 100.0]
    assert data.transactions_used == 4


def test_boundary_days_are_kept():
    data = aggregate(ledger([("2025-01-07", -1, "groceries"), ("2025-02-10", -1, "groceries"),
                             ("2025-03-24", -1, "groceries")]))
    assert data.months == ["2025-01", "2025-02", "2025-03"] and data.dropped_months == []


def test_month_without_rows_counts_as_zero_for_every_category():
    data = aggregate(ledger([
        ("2025-01-02", 3000, "income_main"), ("2025-01-03", -900, "rent"),
        ("2025-03-02", 3000, "income_main"), ("2025-03-26", -900, "rent"),
    ]))
    assert data.months == ["2025-01", "2025-02", "2025-03"]
    assert data.values["income_main"].tolist() == [3000.0, 0.0, 3000.0]
    assert data.values["rent"].tolist() == [900.0, 0.0, 900.0]


def test_amounts_are_positive_by_direction_and_refunds_net_out():
    data = aggregate(ledger([
        ("2025-01-02", 100, "income_main"), ("2025-01-03", -40, "groceries"), ("2025-01-04", 15, "groceries"),
        ("2025-01-30", -10, "leisure"), ("2025-01-30", 30, "leisure"),
    ]))
    assert data.values["income_main"][0] == 100.0
    assert data.values["groceries"][0] == 25.0
    assert data.values["leisure"][0] == 0.0  # net refund is floored at 0


def test_single_partial_month_gives_no_complete_month():
    data = aggregate(ledger([("2025-05-12", -10, "groceries"), ("2025-05-15", -10, "groceries")]))
    assert data.n == 0 and data.dropped_months == ["2025-05"] and data.as_of_month is None


def test_single_complete_month_and_empty_ledger():
    data = aggregate(ledger([("2025-05-03", -10, "groceries"), ("2025-05-28", -10, "groceries")]))
    assert data.months == ["2025-05"]
    empty = aggregate(pd.DataFrame({"month_idx": [], "day": [], "amount": [], "model_category": []}))
    assert empty.n == 0 and empty.months == [] and empty.values == {}
