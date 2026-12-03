"""Every mapping row of plan 01 §7, with dataset-mode defaults, and answer validation."""

from __future__ import annotations

import copy

import pytest

from fintwin.profile import ProfileInputError, ProfileInputs, build_profile
from fintwin.profile.ingest import DatasetRecord, load_dataset
from fintwin.profile.questionnaire import resolve, validate_answers


def first_profile(**match) -> str:
    for pid, rec in sorted(load_dataset().records.items()):
        if all(rec.profile[k] == v for k, v in match.items()):
            return pid
    raise AssertionError(match)


def mapped(pid: str, answers: dict | None = None, **kw):
    return build_profile(ProfileInputs.from_dataset(pid, answers), **kw)


# -- dataset defaults ----------------------------------------------------------------------

def test_dataset_defaults_for_alexia(alexia_profile):
    p = alexia_profile
    assert p.context.age == 21  # age_at_start 20 + 1 whole year from 2025-01-01 to 2026-12
    assert (p.context.canton, p.context.city_id, p.context.country) == ("VD", "lausanne", "CH")
    assert (p.context.household.adults, p.context.household.children) == (1, 0)
    assert p.context.housing_rooms == "1"
    assert (p.context.employment.status, p.context.employment.workload_pct) == ("student", 0)
    assert (p.context.education.highest_completed, p.context.education.in_progress) == ("matura", "bachelor_uni")
    assert p.context.education.field_id is None and p.context.employment.occupation_id is None
    assert p.state.cash_chf == pytest.approx(-16741.11)  # closing cash of 2026-12
    assert p.state.investments_chf == 0 and p.state.debts == []
    assert [g.type for g in p.goals] == ["emergency_fund", "other"]
    assert p.goals[0].target_month == "2029-12" and p.goals[0].goal_id == "G-P00001-01"
    pref = p.preferences
    assert (pref.lifestyle_choice, pref.lifestyle_multiplier, pref.spending_flexibility_pct) == ("moderate", 1, 10)
    assert (pref.emergency_buffer_chf, pref.monthly_saving_chf, pref.risk_tolerance) == (0, 0, "medium")
    assert pref.planned_changes == [] and pref.income_ends_month is None


@pytest.mark.parametrize("household,adults,children,rooms", [
    ("single", 1, 0, "1"), ("couple", 2, 0, "2"), ("family", 2, 2, "4"), ("shared_housing", 1, 0, "room_in_shared_flat")])
def test_household_and_housing_defaults(household, adults, children, rooms):
    p = mapped(first_profile(household_type=household))
    assert (p.context.household.adults, p.context.household.children, p.context.housing_rooms) == (
        adults, children, rooms)


@pytest.mark.parametrize("status,workload", [("employed", 100), ("part_time", 50), ("self_employed", 100),
                                              ("retired", 0), ("unemployed", 0), ("student", 0)])
def test_workload_defaults_by_status(status, workload):
    p = mapped(first_profile(employment_status=status))
    assert p.context.employment.status == status and p.context.employment.workload_pct == workload
    if status != "student":
        assert (p.context.education.highest_completed, p.context.education.in_progress) == ("unknown", None)


def test_dataset_assets_liabilities_and_goal_types():
    with_debt = next(pid for pid, r in sorted(load_dataset().records.items()) if r.liabilities)
    rec = load_dataset().records[with_debt]
    p = mapped(with_debt)
    assert len(p.state.debts) == len(rec.liabilities)
    assert p.state.debts[0].principal_chf == pytest.approx(float(rec.liabilities[0]["opening_principal_chf"]))
    assert p.state.debts[0].type == "personal_loan" and p.state.debts[0].monthly_payment_chf == 0
    with_assets = next(pid for pid, r in sorted(load_dataset().records.items()) if r.investments_chf > 0)
    assert mapped(with_assets).state.investments_chf == pytest.approx(load_dataset().records[with_assets].investments_chf)


def test_goal_type_map_covers_every_goal_name_and_unknown_is_other(monkeypatch):
    names = {"Emergency savings": "emergency_fund", "Housing deposit": "home_deposit",
             "Education flexibility": "education", "Retirement reserve": "retirement",
             "Career transition": "other", "Long-term financial resilience": "other", "Something new": "other"}
    base = ProfileInputs.from_dataset("P00001")
    goals = tuple({"goal_id": f"G{i}", "goal_name": n, "target_amount_chf": 1000, "target_date": "2030-12-31",
                   "priority": "low"} for i, n in enumerate(names))
    rec = DatasetRecord(base.dataset.profile, base.dataset.cash_by_month, base.dataset.opening_cash_chf,
                        base.dataset.investments_chf, base.dataset.liabilities, goals)
    inputs = ProfileInputs(base.profile_id, "dataset", base.display_name, base.transactions, {}, base.as_of_date, rec)
    assert [g.type for g in build_profile(inputs).goals] == list(names.values())


def test_cash_falls_back_to_opening_plus_net_without_closing_balance():
    base = ProfileInputs.from_dataset("P00001")
    rec = DatasetRecord(base.dataset.profile, {}, base.dataset.opening_cash_chf, 0.0, (), ())
    inputs = ProfileInputs(base.profile_id, "dataset", base.display_name, base.transactions, {}, base.as_of_date, rec)
    assert build_profile(inputs).state.cash_chf == pytest.approx(-16741.11, abs=0.01)


# -- answers override defaults / upload mode -----------------------------------------------

def test_every_question_maps_to_its_profile_field(small_profiles):
    p = small_profiles["full"]
    c = p.context
    assert (c.age, c.canton, c.city_id) == (34, "ZH", "zurich")
    assert (c.household.adults, c.household.children, c.housing_rooms) == (2, 1, "3")
    assert (c.employment.status, c.employment.workload_pct) == ("employed", 80)
    assert (c.education.highest_completed, c.education.in_progress) == ("master_uni", None)  # "none" -> null
    assert p.state.cash_chf == 12000 and p.state.investments_chf == 5000
    debt = p.state.debts[0]
    assert (debt.type, debt.principal_chf, debt.annual_interest_rate, debt.monthly_payment_chf) == (
        "car_loan", 9000, 0.045, 300)  # percent -> fraction
    assert p.preferences.income_ends_month == "2027-06"
    assert [(g.name, g.type, g.target_chf, g.target_month, g.priority) for g in p.goals] == [
        ("Holiday", "travel", 3000, "2026-06", "low")]
    pref = p.preferences
    assert (pref.lifestyle_choice, pref.lifestyle_multiplier) == ("follow_income", 1.5)
    assert (pref.spending_flexibility_pct, pref.emergency_buffer_chf, pref.monthly_saving_chf) == (20, 2000, 250)
    assert pref.risk_tolerance == "high"
    assert [(x.category, x.change_pct, x.from_month, x.confidence) for x in pref.planned_changes] == [
        ("restaurants", -20, "2025-12", "high")]


@pytest.mark.parametrize("choice,multiplier", [("keep_same", 0), ("moderate", 1), ("follow_income", 1.5)])
def test_lifestyle_multiplier_mapping(choice, multiplier):
    p = mapped("P00001", {"habits.lifestyle_when_income_rises": choice})
    assert (p.preferences.lifestyle_choice, p.preferences.lifestyle_multiplier) == (choice, multiplier)


def test_minimal_upload_uses_defaults(small_profiles):
    p = small_profiles["minimal"]
    assert p.source == "upload" and p.profile_id.startswith("U-")
    assert (p.context.household.adults, p.context.household.children, p.context.housing_rooms) == (1, 0, "1")
    assert p.context.city_id is None and p.context.education.highest_completed == "unknown"
    assert p.preferences.lifestyle_choice == "moderate" and p.preferences.spending_flexibility_pct == 10
    assert p.preferences.risk_tolerance == "medium" and p.goals == [] and p.state.debts == []
    assert any(w.code == "ASSUMPTION" and w.category == "rent" for w in p.warnings)


def test_city_unknown_keeps_canton_and_warns():
    p = mapped("P00001", {"about.city": "Nowhereville"})
    assert p.context.city_id is None and p.context.canton == "VD"
    assert any(w.code == "CITY_UNKNOWN" for w in p.warnings)
    mismatch = mapped("P00001", {"about.canton": "BE", "about.city": "zurich"})
    assert mismatch.context.city_id is None and any(w.code == "CITY_UNKNOWN" for w in mismatch.warnings)


def test_answers_override_dataset_defaults():
    p = mapped("P00001", {"about.age": 40, "about.household_adults": 2, "money.cash_today_chf": 5.5,
                          "money.investments_chf": 10, "about.employment_status": "employed"})
    assert (p.context.age, p.context.household.adults, p.state.cash_chf, p.state.investments_chf) == (40, 2, 5.5, 10)
    assert p.context.employment.status == "employed" and p.context.employment.workload_pct == 100


def test_observations_are_used_only_without_history():
    answers = {"about.age": 25, "about.canton": "BE", "about.employment_status": "employed",
               "money.cash_today_chf": 100, "money.monthly_net_income_chf": 5000, "money.monthly_rent_chf": 1400}
    with_history = resolve(ProfileInputs.from_upload([{"date": "2025-01-05", "amount_chf": -5, "category": "retail"}],
                                                     answers), "2025-01")
    assert with_history.observations == {"income_main": 5000.0, "rent": 1400.0}  # resolved, applied by the builder only if n = 0
    p = build_profile(ProfileInputs.from_upload([{"date": "2025-01-05", "amount_chf": -5, "category": "retail"}],
                                                answers, as_of_date="2025-02-10"))
    by = {c.category: c for c in p.categories}
    assert p.history.months_used == 0
    assert by["income_main"].months_observed == 1 and by["rent"].months_observed == 1
    assert by["income_main"].stream.mean_chf > 0 and by["groceries"].months_observed == 0


# -- validation ----------------------------------------------------------------------------

@pytest.mark.parametrize("answers", [
    {"unknown.question": 1},
    {"about.age": 200},
    {"about.age": "old"},
    {"about.canton": "XX"},
    {"about.housing_rooms": "9"},
    {"habits.spending_flexibility_pct": 15},
    {"money.income_ends_month": "2027-13"},
    {"money.debts": [{"type": "car_loan"}]},
    {"money.debts": [{"type": "boat", "principal_chf": 1, "annual_interest_rate": 1, "monthly_payment_chf": 1}]},
    {"habits.planned_changes": [{"category": "yachts", "change_pct": 5, "from_month": "2026-01"}]},
    {"habits.planned_changes": [{"category": "rent", "change_pct": 500, "from_month": "2026-01"}]},
    {"goals.list": [{"name": "x", "type": "other", "target_chf": 0, "target_month": "2030-01"}]},
    {"about.occupation_id": "astronaut"},
])
def test_invalid_answers_are_rejected(answers):
    with pytest.raises(ProfileInputError):
        validate_answers(answers)


def test_upload_requires_cash_age_canton_status(answers_small):
    ok = copy.deepcopy(answers_small["answers"])
    assert validate_answers(ok, upload=True)
    for key in ("money.cash_today_chf", "about.age", "about.canton", "about.employment_status"):
        bad = {k: v for k, v in ok.items() if k != key}
        with pytest.raises(ProfileInputError, match=key):
            validate_answers(bad, upload=True)


def test_answers_document_and_mapping_are_both_accepted_and_none_is_unanswered(answers_small):
    doc = validate_answers(answers_small)
    assert doc == validate_answers(answers_small["answers"])
    assert "about.age" not in validate_answers({"about.age": None})
    with pytest.raises(ProfileInputError):
        validate_answers({"schema_version": "9", "answers": {}})
