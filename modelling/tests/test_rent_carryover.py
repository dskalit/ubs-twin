"""Plan 03 §7.3 (partial carry-over of the rent level) and §11 (``context_factor_carryover``)."""

from __future__ import annotations

import numpy as np
import pytest
from engine_helpers import compile_tree, employed_profile, event, make_request, node

from fintwin.engine.config import carryover_factor, load_engine_config
from fintwin.engine.run import run_request
from fintwin.profile.models import Profile

CLIP = (0.25, 4.0)


def test_rent_factor_is_dampened_by_the_exponent_and_limited():
    assert carryover_factor(2.28, "rent", CLIP) == pytest.approx(1.51, abs=0.005)
    assert carryover_factor(0.97, "rent", CLIP) == pytest.approx(0.985, abs=0.001)
    assert carryover_factor(1.0, "rent", CLIP) == pytest.approx(1.0)
    assert carryover_factor(10.0, "rent", CLIP) == 2.0  # factor_clip 4, then 4 ** 0.5 = 2 (upper limit)
    assert carryover_factor(0.1, "rent", CLIP) == 0.5  # factor_clip 0.25, then 0.25 ** 0.5 = 0.5 (lower limit)
    out = carryover_factor(np.array([0.1, 0.97, 2.28, 9.0]), "rent", CLIP)
    assert out == pytest.approx([0.5, 0.985, 1.51, 2.0], abs=0.005)


def test_health_insurance_uses_the_same_carryover_and_other_categories_keep_exponent_one():
    # plan 03 §7.3: health_insurance uses the same rule as rent (decision log 2026-12-03)
    assert carryover_factor(0.25, "health_insurance", CLIP) == pytest.approx(0.5)
    assert carryover_factor(0.56, "health_insurance", CLIP) == pytest.approx(0.56 ** 0.5)
    assert carryover_factor(2.28, "transport", CLIP) == pytest.approx(2.28)
    assert carryover_factor(10.0, "transport", CLIP) == 4.0
    assert set(load_engine_config()["context_factor_carryover"]) == {"rent", "health_insurance"}
    assert load_engine_config().why_of("context_factor_carryover")


def with_reference(profile: Profile, category: str, value: float) -> Profile:
    doc = profile.model_dump(by_alias=True, mode="json")
    for cat in doc["categories"]:
        if cat["category"] == category:
            cat["personal_factor"]["reference"]["value_chf"] = value
    return Profile.model_validate(doc)


def rent_path(profile: Profile):
    tree = node("root", [], [node("mv", [event("mv", "move", 6, city_id="zurich", housing_rooms="1")])])
    out = run_request(make_request(profile, tree, n_paths=200, horizon=24), profile)
    ep = out.by_id("root/mv").expected
    li = next(li for li in ep.line_items if li.item_id == "rent")
    return li, ep


def test_expected_rent_after_a_move_follows_the_square_root_of_the_factor_and_is_unchanged_before():
    base = employed_profile()  # rent 1,300 at the reference value 1,300 / 1.53
    low = with_reference(base, "rent", 1300.0 / 2.28)  # factor 2.28
    high = with_reference(base, "rent", 1300.0 / 0.97)  # factor 0.97
    li_low, _ = rent_path(low)
    li_high, _ = rent_path(high)
    assert li_low.values[:6] == pytest.approx(li_high.values[:6])  # own amount before the move
    assert li_low.values[0] == pytest.approx(1300.0, rel=0.02)
    # same reference, same index: the ratio after the move is the ratio of the dampened factors
    assert li_low.values[8] / li_high.values[8] == pytest.approx(np.sqrt(2.28 / 0.97), rel=0.01)


def test_trace_shows_the_dampened_level_and_the_exponent_as_config_inputs():
    profile = employed_profile()
    li, _ = rent_path(profile)
    before, after = li.segments[0], li.segments[1]
    assert "carried over" not in before.formula and "carried over" in after.formula
    by_name = {i.name: i for i in after.inputs}
    level = next(i for n, i in by_name.items() if n.startswith("your rent level, partly carried over"))
    pf = next(c for c in profile.categories if c.category == "rent").personal_factor
    assert level.origin == "profile" and level.value == pytest.approx(pf.value ** 0.5)
    exponent = by_name["carry-over exponent of your rent level"]
    assert exponent.origin == "config" and exponent.value == 0.5 and exponent.quality == "placeholder"
    limits = by_name["limits of your rent level after the change"]
    assert limits.origin == "config" and limits.value == "0.5 to 2"
    assert not any(n.startswith("your personal factor") for n in by_name)


def test_exponent_is_listed_in_the_result_assumptions():
    import copy

    from engine_helpers import EXAMPLE_REQUEST, student_profile

    from fintwin.analysis.assemble import scenario_result

    req = copy.deepcopy(EXAMPLE_REQUEST)
    req.update({"n_paths": 200, "horizon_months": 36})
    res = scenario_result(student_profile(), req, analysis_n_paths=200)
    rows = [a for a in res["assumptions"] if a["name"] == "carry-over exponent of your rent level"]
    assert len(rows) == 1 and rows[0]["origin"] == "config" and rows[0]["value"] == 0.5 and rows[0]["used_in"]


def test_compile_move_trace_keeps_one_factor_input():
    tl = compile_tree(employed_profile(), node("root", [event("mv", "move", 6, city_id="zurich")]))[0]
    second = tl.items["rent"].trace_segments()[1]
    assert sum("rent level, partly carried over" in i.name for i in second.inputs) == 1
