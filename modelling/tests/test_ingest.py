"""Validation rules of plan 01 §3.1 and the dataset / upload readers (plan 01 §2)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

import fintwin.profile as profile_pkg
from fintwin.profile import ProfileInputError, ProfileInputs, list_profile_ids
from fintwin.profile.ingest import clean_transactions, dataset_as_of_date


def raw(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(rows)


def row(date="2025-03-10", amount=-10.0, category="groceries", **extra) -> dict:
    return {"date": date, "amount_chf": amount, "category": category, **extra}


def codes(result) -> list[str]:
    return [w.code for w in result.warnings]


def test_clean_rows_pass_unchanged():
    result = clean_transactions(raw([row(), row("2025-03-11", 100, "salary_or_support")]), "2025-03-31")
    assert len(result.frame) == 2 and result.warnings == []
    assert result.frame["month_idx"].tolist() == [2025 * 12 + 2] * 2


@pytest.mark.parametrize("missing", ["date", "amount_chf", "category"])
def test_missing_required_column_is_rejected(missing):
    frame = raw([row()]).drop(columns=[missing])
    with pytest.raises(ProfileInputError, match=missing):
        clean_transactions(frame, "2025-03-31")


def test_foreign_currency_is_rejected_chf_is_fine():
    with pytest.raises(ProfileInputError, match="EUR"):
        clean_transactions(raw([row(currency="CHF"), row(currency="EUR")]), "2025-03-31")
    assert len(clean_transactions(raw([row(currency="CHF")]), "2025-03-31").frame) == 1


def test_unparseable_and_zero_rows_are_dropped_with_one_warning():
    frame = raw([row(), row(date="not a date"), row(amount="abc"), row(amount=0), row(date="2025-13-40")])
    result = clean_transactions(frame, "2025-03-31")
    assert len(result.frame) == 1
    assert codes(result) == ["ROWS_DROPPED_INVALID"] and "4 row" in result.warnings[0].message


def test_upload_without_any_valid_row_is_rejected():
    frame = raw([row(date="soon"), row(date="never"), row(amount=0)])
    with pytest.raises(ProfileInputError, match=r"no valid transactions \(3 rows dropped"):
        clean_transactions(frame, "2025-03-31")
    assert clean_transactions(raw([]).reindex(columns=["date", "amount_chf", "category"]), None).frame.empty


def test_duplicate_transaction_id_keeps_first():
    frame = raw([row(transaction_id="A", amount=-1), row(transaction_id="A", amount=-2), row(transaction_id="B")])
    result = clean_transactions(frame, "2025-03-31")
    assert result.frame["amount"].tolist() == [-1.0, -10.0]
    assert codes(result) == ["DUPLICATE_TRANSACTIONS"]


def test_sign_contradicting_type_is_kept_and_warned():
    frame = raw([row(amount=-50, category="salary_or_support", transaction_type="income"),
                 row(amount=20, transaction_type="expense"), row(amount=-5, transaction_type="expense")])
    result = clean_transactions(frame, "2025-03-31")
    assert len(result.frame) == 3 and result.frame["amount"].tolist() == [-50.0, 20.0, -5.0]
    assert codes(result) == ["SIGN_MISMATCH"] and "2 row" in result.warnings[0].message


def test_future_rows_follow_explicit_as_of_date_not_the_clock():
    frame = raw([row("2025-03-10"), row("2025-03-31"), row("2025-04-01")])
    early = clean_transactions(frame, "2025-03-31")
    assert len(early.frame) == 2 and codes(early) == ["FUTURE_TRANSACTIONS"]
    late = clean_transactions(frame, "2030-01-01")
    assert len(late.frame) == 3 and late.warnings == []
    default = clean_transactions(frame, None)  # default: latest date of the data
    assert default.as_of_date == "2025-04-01" and len(default.frame) == 3


def test_history_end_month_drops_later_rows_silently():
    frame = raw([row("2025-03-10"), row("2025-04-02"), row("2025-05-02")])
    result = clean_transactions(frame, "2025-12-31", history_end_month="2025-04")
    assert len(result.frame) == 2 and result.warnings == []


def test_unknown_blank_category_is_labelled():
    result = clean_transactions(raw([row(category="  ")]), "2025-03-31")
    assert result.frame["category"].tolist() == ["uncategorised"]


def test_category_names_are_normalised_before_the_map_lookup():
    from fintwin.profile.categorise import assign_model_categories

    names = ["Groceries", "housing rent", " Health-Insurance ", "SALARY_OR_SUPPORT", "Gym  Membership"]
    result = clean_transactions(raw([row(category=n, amount=-5) for n in names]), "2025-03-31")
    assert result.frame["category"].tolist() == ["groceries", "housing_rent", "health_insurance",
                                                 "salary_or_support", "gym_membership"]
    ledger, warnings, other = assign_model_categories(result.frame)
    assert ledger["model_category"].tolist()[:4] == ["groceries", "rent", "health_insurance", "income_main"]
    assert [w.code for w in warnings] == ["UNKNOWN_CATEGORY"] and other == {"other_expense": ["gym_membership"]}


def test_invalid_as_of_date_is_rejected(ledger_small):
    with pytest.raises(ProfileInputError, match="as_of_date"):
        ProfileInputs.from_upload(ledger_small, {"about.age": 30, "about.canton": "ZH",
                                                 "about.employment_status": "employed", "money.cash_today_chf": 0},
                                  as_of_date="31.12.2025")


def test_profile_package_never_reads_the_clock():
    source = "\n".join(p.read_text(encoding="utf-8") for p in Path(profile_pkg.__file__).parent.glob("*.py"))
    for forbidden in ("datetime.now", "date.today", "time.time(", "Timestamp.now", "Timestamp.today", "utcnow"):
        assert forbidden not in source


def test_dataset_as_of_date_is_the_latest_transaction_of_the_file():
    assert dataset_as_of_date() == "2026-12-28"
    assert ProfileInputs.from_dataset("P00001").as_of_date == "2026-12-28"
    assert ProfileInputs.from_dataset("P00500").as_of_date == "2026-12-28"


def test_dataset_ids_and_unknown_id():
    ids = list_profile_ids()
    assert len(ids) == 1200 and ids[0] == "P00001" and ids == sorted(ids)
    with pytest.raises(ProfileInputError):
        ProfileInputs.from_dataset("P99999")


def test_upload_id_is_content_hash_and_deterministic(ledger_small, answers_small):
    a = ProfileInputs.from_upload(ledger_small, answers_small)
    b = ProfileInputs.from_upload(pd.read_csv(ledger_small, dtype=str, keep_default_na=False), answers_small)
    assert a.profile_id == b.profile_id and a.profile_id.startswith("U-") and len(a.profile_id) == 10
    other = ProfileInputs.from_upload(ledger_small, {**answers_small, "answers": {
        **answers_small["answers"], "money.cash_today_chf": 1}})
    assert other.profile_id != a.profile_id


def test_upload_accepts_rows_as_list_and_json(tmp_path, answers_small):
    rows = [{"date": "2025-01-05", "amount_chf": -10, "category": "groceries"}]
    inputs = ProfileInputs.from_upload(rows, answers_small)
    assert len(inputs.transactions) == 1
    path = tmp_path / "tx.json"
    path.write_text('[{"date": "2025-01-05", "amount_chf": -10, "category": "groceries"}]', encoding="utf-8")
    assert len(ProfileInputs.from_upload(path, answers_small).transactions) == 1
