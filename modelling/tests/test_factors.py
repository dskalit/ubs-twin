"""Personal factors (plan 01 §6)."""

from __future__ import annotations

import pytest

from fintwin.profile.factors import age_group, compute_factors
from fintwin.profile.models import Context, Education, Employment, Household
from fintwin.profile.posterior import NIG
from fintwin.reference.catalog import GeoKey, ReferenceMissing
from fintwin.reference.lookup import lookup, value_at
from fintwin.rng import named_stream


def context(**kw) -> Context:
    base = dict(age=30, canton="ZH", city_id="zurich", country="CH", household=Household(adults=1, children=0),
                housing_rooms="2", employment=Employment(status="employed", workload_pct=100, occupation_id=None),
                education=Education(highest_completed="master_uni", in_progress=None, field_id=None))
    base.update(kw)
    return Context(**base)


def tight(mu: float) -> NIG:
    return NIG(mu, 1e6, 50.0, 1.0)  # posterior mean mu with a very small spread


def run(streams, tables, ctx=None, month="2026-12"):
    return compute_factors(streams, tables, ctx or context(), month, named_stream(0, "profile.factors"))


def test_rent_factor_is_mu_over_uprated_reference():
    ref = value_at(lookup("rents", "net_rent_monthly", ["median", "mean"], {"rooms": "2"}, GeoKey("city", "zurich"),
                          period="2026"), "2026-12", "cpi")
    result, _ = run({"rent": tight(1500.0)}, {"rent": "rents"})
    factor = result["rent"]
    assert factor.value == pytest.approx(1500.0 / ref.value, rel=1e-3)
    assert factor.ci90[0] <= factor.value <= factor.ci90[1]
    assert factor.reference.value_chf == pytest.approx(ref.value)
    assert (factor.reference.table, factor.reference.metric) == ("rents", "net_rent_monthly")
    assert factor.reference.keys["rooms"] == "2" and factor.reference.source_id == ref.source_id


def test_reference_is_uprated_to_as_of_month():
    early, _ = run({"rent": tight(1500.0)}, {"rent": "rents"}, month="2024-06")
    late, _ = run({"rent": tight(1500.0)}, {"rent": "rents"}, month="2026-12")
    assert early["rent"].reference.value_chf != late["rent"].reference.value_chf


def test_factor_is_clamped_with_warning():
    result, warnings = run({"rent": tight(100_000.0)}, {"rent": "rents"})
    assert result["rent"].value == 4 and result["rent"].ci90 == [4, 4]
    assert [w.code for w in warnings if w.code == "FACTOR_CLAMPED"] == ["FACTOR_CLAMPED"]
    low, warnings = run({"rent": tight(1.0)}, {"rent": "rents"})
    assert low["rent"].value == 0.25 and any(w.code == "FACTOR_CLAMPED" for w in warnings)


def test_missing_reference_gives_null_and_warning(monkeypatch):
    # transport now has real data: make the reference genuinely unresolvable instead
    import fintwin.profile.factors as factors
    real = factors.lookup

    def no_transport(table, *args, **kwargs):
        if table == "transport":
            raise ReferenceMissing("no transport reference (test)")
        return real(table, *args, **kwargs)

    monkeypatch.setattr(factors, "lookup", no_transport)
    result, warnings = run({"transport": tight(80.0)}, {"transport": "transport"})
    assert result["transport"] is None
    assert [(w.code, w.category) for w in warnings] == [("REFERENCE_MISSING", "transport")]


def test_reference_warnings_are_copied_with_category():
    # a city without its own rent row falls back to canton / country: the warning travels into the profile
    result, warnings = run({"rent": tight(700.0)}, {"rent": "rents"},
                           context(housing_rooms="room_in_shared_flat", city_id="lausanne", canton="VD"))
    assert result["rent"].reference.fallback_level in {"canton", "region", "country"}
    assert any(w.code == "REFERENCE_FALLBACK" and w.category == "rent" for w in warnings)


def test_health_insurance_sums_over_household_members_and_lists_assumption():
    single, warn = run({"health_insurance": tight(400.0)}, {"health_insurance": "health_insurance"})
    family, _ = run({"health_insurance": tight(400.0)}, {"health_insurance": "health_insurance"},
                    context(household=Household(adults=2, children=2)))
    s, f = single["health_insurance"].reference, family["health_insurance"].reference
    assert f.value_chf > 2 * s.value_chf
    assert single["health_insurance"].value > family["health_insurance"].value
    assert f.keys["members"] == "adult_26_plus:2,child_0_18:2"
    assert f.keys["deductible_chf"] == "adult_26_plus:300,child_0_18:0"
    assert any(w.code == "ASSUMPTION" and w.category == "health_insurance" for w in warn)


def test_age_groups():
    assert [age_group(a) for a in (15, 18, 19, 25, 26, 80)] == [
        "child_0_18", "child_0_18", "young_adult_19_25", "young_adult_19_25", "adult_26_plus", "adult_26_plus"]


def test_factor_draws_depend_only_on_the_named_stream():
    first, _ = run({"rent": NIG(1500.0, 3.0, 5.0, 4000.0)}, {"rent": "rents"})
    second, _ = run({"rent": NIG(1500.0, 3.0, 5.0, 4000.0)}, {"rent": "rents"})
    assert first == second
