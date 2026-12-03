"""``move`` (plan 03 §4.3): context change, moving cost, rent/health/transport recomputed (§7.3)."""

from __future__ import annotations

import numpy as np
import pytest
from fintwin.reference.catalog import ReferenceMissing
from engine_helpers import codes, compile_tree, employed_profile, event, node


@pytest.fixture(scope="module")
def profile():
    return employed_profile()  # Lausanne, rent 1,300 for 2 rooms, health 380


def moved(profile, **params):
    base = {"city_id": "zurich"}
    base.update(params)
    return compile_tree(profile, node("root", [event("mv", "move", 6, **base)]))[0]


def test_context_changes_from_the_start_month(profile):
    tl = moved(profile, housing_rooms="3")
    assert tl.contexts[5].city_id == "lausanne" and tl.contexts[5].canton == "VD"
    ctx = tl.contexts[6]
    assert (ctx.city_id, ctx.canton, ctx.great_region, ctx.housing_rooms) == ("zurich", "ZH", "CH04", "3")
    assert tl.contexts[59].city_id == "zurich"
    assert [(e.event_id, e.start_t, e.end_t) for e in tl.events] == [("mv", 6, None)]


def test_rooms_default_to_unchanged(profile):
    assert moved(profile).contexts[6].housing_rooms == "2"


def test_moving_cost_default_from_rule_and_given(profile):
    tl = moved(profile)
    cost = tl.items["moving_cost:mv"]
    assert cost.kind == "schedule" and cost.direction == "out" and cost.index == "price"
    assert np.flatnonzero(cost.amounts).tolist() == [6] and cost.active.tolist().count(True) == 1
    assert cost.amounts[6] == pytest.approx(1500 * 1.0, rel=0.3)  # CHF 1,500 (2026) uprated to 2027
    seg = cost.trace_segments()[0]
    assert seg.formula.startswith("moving cost") and seg.inputs[0].source_id and seg.inputs[0].origin == "rule"
    given = moved(profile, moving_cost_chf=2300)
    assert given.items["moving_cost:mv"].amounts[6] == 2300 and given.items["moving_cost:mv"].index is None


def test_rent_is_recomputed_with_factor_and_new_lease_premium(profile):
    tl = moved(profile, housing_rooms="3")
    rent = tl.items["rent"]
    assert np.isnan(rent.ref_series[:6]).all() and not np.isnan(rent.ref_series[6:]).any()
    ref, premium = rent.ref_series[6], tl.contexts[6].lease_premium
    assert premium == pytest.approx(0.2)  # rule new_lease_premium, canton ZH
    first, second = rent.trace_segments()
    assert (first.from_t, first.to_t, second.from_t, second.to_t) == (0, 6, 6, 60)
    assert "your rent level, partly carried over" in second.formula and "new-lease premium" in second.formula
    names = {i.name for i in second.inputs}
    assert any(n.startswith("reference rent (zurich, 3") for n in names) and "new-lease premium" in names
    assert any(i.origin == "reference" and i.source_id for i in second.inputs)
    assert 1500 < ref < 3000  # Zurich 3 rooms x 1.2 (uprated), a plausible range


def test_no_new_lease_means_no_premium(profile):
    tl = moved(profile, new_lease=False)
    assert tl.contexts[6].lease_premium == 0.0
    assert "new-lease premium" not in tl.items["rent"].trace_segments()[1].formula


def test_health_insurance_follows_the_canton(profile):
    tl = moved(profile)
    health = tl.items["health_insurance"]
    assert np.isnan(health.ref_series[:6]).all()
    assert health.ref_series[6] > 0
    second = health.trace_segments()[1]
    assert any(i.name.startswith("premium adult_26_plus") for i in second.inputs)


def test_transport_missing_reference_keeps_own_amount_with_warning(profile, monkeypatch):
    # transport now has real data: make the reference genuinely unresolvable instead
    import fintwin.engine.refs as engine_refs
    real = engine_refs.lookup

    def no_transport(table, *args, **kwargs):
        if table == "transport":
            raise ReferenceMissing("no transport reference (test)")
        return real(table, *args, **kwargs)

    monkeypatch.setattr(engine_refs, "lookup", no_transport)
    tl = moved(profile)
    assert np.isnan(tl.items["transport"].ref_series).all()
    assert "REFERENCE_MISSING" in codes(tl)


def test_missing_personal_factor_defaults_to_one_with_warning():
    base = employed_profile()
    doc = base.model_dump(by_alias=True)
    for cat in doc["categories"]:
        if cat["category"] == "rent":
            cat["personal_factor"] = None
    from fintwin.profile.models import Profile
    tl = compile_tree(Profile.model_validate(doc), node("root", [event("mv", "move", 6, city_id="bern")]))[0]
    assert tl.items["rent"].ref_default_factor and "FACTOR_DEFAULTED" in codes(tl)
    assert "× 1.0" in tl.items["rent"].trace_segments()[1].formula


def test_health_premium_group_changes_at_26():
    young = employed_profile(age=25, income=3000)
    tl = compile_tree(young, node("root"), branch_index=0)[0]
    health = tl.items["health_insurance"]
    assert np.isnan(health.ref_series[0]) and not np.isnan(health.ref_series[12:]).any()
    first_ref = np.flatnonzero(~np.isnan(health.ref_series))[0]
    assert first_ref == 12 and tl.contexts[12].age == 26  # birthday unknown: one year per 12 months
