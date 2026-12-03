"""build_profile end to end: determinism, modes, edge cases (plan 01 §9)."""

from __future__ import annotations

import json

import pytest

from fintwin.profile import ProfileInputError, ProfileInputs, build_profile, schema_errors
from fintwin.profile.builder import ProfileSchemaError
from fintwin.profile.ingest import list_profile_ids
from fintwin.profile.priors import build_peer_priors, load_peer_priors


def dump(profile) -> str:
    return json.dumps(profile.to_json_dict(), sort_keys=True)


def test_build_is_deterministic():
    assert dump(build_profile("P00007")) == dump(build_profile("P00007"))


def test_profile_is_schema_valid_and_sorted(alexia_profile):
    doc = alexia_profile.to_json_dict()
    assert schema_errors(doc) == []
    warnings = [(w["code"], w["message"], w.get("category", "")) for w in doc["warnings"]]
    assert warnings == sorted(warnings)
    assert [c["category"] for c in doc["categories"]][:3] == ["income_main", "bonus", "rent"]


def test_every_map_category_has_a_posterior_even_without_data():
    answers = {"about.age": 30, "about.canton": "BE", "about.employment_status": "employed", "money.cash_today_chf": 0}
    p = build_profile(ProfileInputs.from_upload([], answers, as_of_date="2026-03-15"))
    names = {c.category for c in p.categories}
    assert {"income_main", "bonus", "rent", "transport", "study_costs"} <= names
    by = {c.category: c for c in p.categories}
    assert by["transport"].months_observed == 0 and by["transport"].prior_weight == 1  # prior only (n = 0)
    assert by["study_costs"].event.eligible_months == [2, 9]
    assert all((c.stream is None) != (c.event is None) for c in p.categories)


def test_absent_stream_category_is_n_zero_observations(small_profiles):
    """A mapped stream category missing from the ledger is learned as zero, never given the peer amount."""
    p = small_profiles["minimal"]  # the ledger has no transport rows
    prior = load_peer_priors().select("employed", 30)[0].streams["transport"]
    transport = next(c for c in p.categories if c.category == "transport")
    assert transport.months_observed == 8 == p.history.months_used
    expected = (prior.kappa0 * prior.mu0) / (prior.kappa0 + 8)  # zeros pull the posterior mean towards 0
    assert transport.stream.mean_chf == pytest.approx(expected, rel=1e-3) and expected < prior.mu0 / 1.5
    info = [w for w in p.warnings if w.code == "CATEGORY_NOT_OBSERVED" and w.category == "transport"]
    assert len(info) == 1 and "zero" in info[0].message


def test_person_without_rent_is_not_given_a_peer_rent():
    rows = [{"date": f"2025-{m:02d}-{d:02d}", "amount_chf": a, "category": c} for m in range(1, 7)
            for d, a, c in ((2, 4000, "salary_or_support"), (10, -300, "groceries"), (27, -50, "telecom"))]
    answers = {"about.age": 30, "about.canton": "ZH", "about.employment_status": "employed", "money.cash_today_chf": 0}
    p = build_profile(ProfileInputs.from_upload(rows, answers))
    rent = next(c for c in p.categories if c.category == "rent")
    assert rent.months_observed == 6 and rent.stream.mean_chf < 700  # peers pay about CHF 2,000


def test_capitalised_category_names_do_not_change_the_profile(ledger_small, answers_small):
    import pandas as pd

    frame = pd.read_csv(ledger_small, dtype=str)
    shouty = frame.assign(category=frame["category"].str.replace("_", " ").str.title())
    a = build_profile(ProfileInputs.from_upload(frame, answers_small))
    b = build_profile(ProfileInputs.from_upload(shouty, answers_small))
    assert [c.stream for c in a.categories] == [c.stream for c in b.categories]
    assert not any(w.code == "UNKNOWN_CATEGORY" and "salary" in w.message for w in b.warnings)


def test_unknown_category_becomes_other_expense_with_warning(small_profiles):
    p = small_profiles["full"]
    other = next(c for c in p.categories if c.category == "other_expense")
    assert other.ledger_categories == ["gym_membership"] and other.model == "stream" and other.direction == "out"
    assert other.stream.mean_chf == pytest.approx(50, rel=0.05) and other.months_observed == 8
    assert any(w.code == "UNKNOWN_CATEGORY" and "gym_membership" in w.message for w in p.warnings)


def test_upload_history_posteriors_and_hand_checked_values(small_profiles):
    p = small_profiles["full"]
    assert (p.history.first_month, p.history.last_month, p.history.months_used) == ("2025-01", "2025-08", 8)
    assert p.history.transactions_used == 58 and p.as_of_month == "2025-08"
    rent = next(c for c in p.categories if c.category == "rent")
    assert rent.stream.mean_chf == pytest.approx(1500, abs=2)  # data dominate the prior
    assert rent.stream.posterior.kappa > 8 and rent.prior_weight < 0.01
    unexpected = next(c for c in p.categories if c.category == "unexpected_expense")
    assert unexpected.months_observed == 8 and unexpected.event.occurrence_posterior.a > 2  # 2 of 8 months
    assert any(w.code == "CATEGORY_NOT_OBSERVED" and w.category == "transport" for w in p.warnings)


def test_insufficient_history_warns_and_priors_dominate():
    rows = [{"date": "2025-01-02", "amount_chf": 3000, "category": "salary_or_support"},
            {"date": "2025-01-29", "amount_chf": -900, "category": "housing_rent"},
            {"date": "2025-02-03", "amount_chf": 3000, "category": "salary_or_support"},
            {"date": "2025-02-28", "amount_chf": -900, "category": "housing_rent"}]
    answers = {"about.age": 30, "about.canton": "ZH", "about.employment_status": "employed", "money.cash_today_chf": 0}
    p = build_profile(ProfileInputs.from_upload(rows, answers))
    assert p.history.months_used == 2 and any(w.code == "INSUFFICIENT_HISTORY" for w in p.warnings)
    income = next(c for c in p.categories if c.category == "income_main")
    assert income.stream.mean_chf == pytest.approx(3000, rel=0.35) and 0 < income.prior_weight <= 1


def test_no_transactions_is_prior_only_and_needs_a_date():
    answers = {"about.age": 30, "about.canton": "ZH", "about.employment_status": "employed", "money.cash_today_chf": 0}
    with pytest.raises(ProfileInputError, match="as_of_date"):
        build_profile(ProfileInputs.from_upload([], answers))
    p = build_profile(ProfileInputs.from_upload([], answers, as_of_date="2026-03-15"))
    assert p.as_of_month == "2026-03" and p.history.months_used == 0 and p.history.first_month is None
    assert all(c.months_observed == 0 for c in p.categories if c.model == "stream")
    assert 0 < p.confidence.overall <= 1


def test_history_end_month_and_as_of_date_overrides():
    full = build_profile("P00001")
    cut = build_profile("P00001", history_end_month="2025-12")
    assert (cut.as_of_month, cut.history.months_used) == ("2025-12", 12)
    assert cut.context.age == 20 and full.context.age == 21
    assert cut.state.cash_chf != full.state.cash_chf
    early = build_profile("P00001", as_of_date="2026-06-15")  # later rows are future rows: dropped
    assert early.as_of_month == "2026-05" and any(w.code == "FUTURE_TRANSACTIONS" for w in early.warnings)
    assert early.history.dropped_months == ["2026-06"]


def test_peer_priors_can_be_replaced():
    """Leave-one-out priors (without P00001) change the student group from 39 to 38 peers."""
    from fintwin.profile.ingest import load_dataset

    records = load_dataset().records
    students = [i for i, r in sorted(records.items()) if r.profile["employment_status"] == "student"]
    others = [i for i in list_profile_ids() if i not in students][:100]
    own = build_peer_priors([i for i in students + others if i != "P00001"])
    replaced, default = build_profile("P00001", peer_priors=own), build_profile("P00001")
    assert (default.peer_group.key, default.peer_group.size) == ("student|*", 39)
    assert (replaced.peer_group.key, replaced.peer_group.size) == ("student|*", 38)
    assert replaced.confidence != default.confidence


def test_apprentice_uses_student_peers(answers_small, ledger_small):
    answers = {**answers_small["answers"], "about.employment_status": "apprentice", "about.age": 19}
    p = build_profile(ProfileInputs.from_upload(ledger_small, answers))
    assert p.context.employment.status == "apprentice" and p.peer_group.employment_status == "student"
    assert p.peer_group.fallback_level == "status"


def test_person_eligible_months_include_own_occurrence_months():
    rows = [{"date": f"2025-{m:02d}-{d:02d}", "amount_chf": a, "category": c} for m in range(1, 13) for d, a, c in
            ((2, 3000, "salary_or_support"), (28, -900, "housing_rent"))]
    rows.append({"date": "2025-06-10", "amount_chf": 5000, "category": "annual_bonus"})  # population: December only
    answers = {"about.age": 30, "about.canton": "ZH", "about.employment_status": "employed", "money.cash_today_chf": 0}
    p = build_profile(ProfileInputs.from_upload(rows, answers))
    bonus = next(c for c in p.categories if c.category == "bonus")
    prior = load_peer_priors().groups["employed|26-35"].events["bonus"]
    assert bonus.event.eligible_months == [6, 12] and bonus.months_observed == 2
    assert bonus.event.occurrence_posterior.a == pytest.approx(prior.a0 + 1)  # the June bonus counts
    assert bonus.event.occurrence_posterior.b == pytest.approx(prior.b0 + 1)  # December without bonus
    assert not any(w.code == "EVENT_OUTSIDE_ELIGIBLE_MONTHS" for w in p.warnings)
    assert bonus.event.size_posterior.kappa == pytest.approx(prior.size_kappa0 + 1)
    other = next(c for c in small_default().categories if c.category == "bonus")
    assert other.event.eligible_months == [12]


def small_default():
    return build_profile("P00001")


def test_schema_violation_fails_loudly_in_strict_mode(monkeypatch):
    import fintwin.profile.builder as builder

    monkeypatch.setattr(builder, "schema_errors", lambda doc: ["boom"])
    with pytest.raises(ProfileSchemaError):
        build_profile("P00001", strict=True)
    loose = build_profile("P00001", strict=False)
    assert any(w.code == "SCHEMA_INVALID" for w in loose.warnings)


def test_event_sizes_are_capped_summary_is_finite(alexia_profile):
    for c in alexia_profile.categories:
        if c.event:
            assert 0 < c.event.size_median_chf <= c.event.size_mean_chf < 1e6
