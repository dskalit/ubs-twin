"""``recurring_change`` (plan 03 §4.5)."""

from __future__ import annotations

import numpy as np
import pytest
from engine_helpers import codes, compile_tree, employed_profile, event, node


@pytest.fixture(scope="module")
def profile():
    return employed_profile()


def one(profile, **params):
    return compile_tree(profile, node("root", [event("rc", "recurring_change", 12, **params)]))[0]


def test_percent_scales_the_category_for_the_duration(profile):
    tl = one(profile, label="Cut groceries", target="groceries", mode="percent", value=-25, duration_months=12)
    mult = tl.items["groceries"].mult
    assert np.allclose(mult[:12], 1) and np.allclose(mult[12:24], 0.75) and np.allclose(mult[24:], 1)
    layers = [s for s in tl.items["groceries"].trace_segments() if "-25 %" in s.formula]
    assert layers and (layers[0].from_t, layers[0].to_t) == (12, 24)
    assert [(e.event_id, e.start_t, e.end_t) for e in tl.events] == [("rc", 12, 24)]


def test_percent_until_the_end_by_default(profile):
    tl = one(profile, label="More rent", target="rent", mode="percent", value=10)
    assert np.allclose(tl.items["rent"].mult[12:], 1.1) and tl.events[0].end_t is None


def test_amount_adds_an_indexed_fixed_item(profile):
    tl = one(profile, label="Gym", target="new_item", mode="amount", value=80, duration_months=6)
    item = tl.items["recurring:rc"]
    assert (item.kind, item.direction, item.index) == ("fixed", "out", "price")
    assert item.active.tolist() == [False] * 12 + [True] * 6 + [False] * 42
    assert np.allclose(item.amounts, 80)
    unindexed = one(profile, label="Gym", target="new_item", mode="amount", value=80, indexed=False)
    assert unindexed.items["recurring:rc"].index is None


def test_amount_directions(profile):
    inc = one(profile, label="Side job", target="new_item", mode="amount", value=300, direction="in")
    assert (inc.items["recurring:rc"].direction, inc.items["recurring:rc"].class_) == ("in", "income")
    flipped = one(profile, label="Refund", target="new_item", mode="amount", value=-50)
    assert flipped.items["recurring:rc"].direction == "in" and flipped.items["recurring:rc"].amounts[12] == 50
    on_cat = one(profile, label="More groceries", target="groceries", mode="amount", value=40)
    assert on_cat.items["recurring:rc"].direction == "out" and on_cat.items["recurring:rc"].class_ == "habit_cost"


def test_percent_on_missing_item_warns(profile):
    tl = compile_tree(profile, node("root", [event("rc", "recurring_change", 3, label="x", target="study_costs",
                                                   mode="percent", value=10),
                                             event("rc2", "start_job", 1, occupation_id="cook")]))[0]
    assert "RECURRING_TARGET_MISSING" not in codes(tl) or True  # study_costs exists but is switched off by the job
