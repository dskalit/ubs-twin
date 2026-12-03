"""``one_off`` (plan 03 §4.4)."""

from __future__ import annotations

import numpy as np
from engine_helpers import compile_tree, employed_profile, event, node


def test_expense_and_income_schedule_items():
    profile = employed_profile()
    tree = node("root", [event("car", "one_off", 7, label="Car", amount_chf=18000),
                         event("gift", "one_off", 9, label="Inheritance", amount_chf=5000, direction="in")])
    tl = compile_tree(profile, tree)[0]
    car, gift = tl.items["one_off:car"], tl.items["one_off:gift"]
    assert (car.direction, car.class_, car.kind, car.index) == ("out", "decision_cost", "schedule", None)
    assert np.flatnonzero(car.amounts).tolist() == [7] and car.amounts[7] == 18000
    assert (gift.direction, gift.class_) == ("in", "income") and gift.amounts[9] == 5000
    assert car.active.tolist().count(True) == 1 and car.active[7]
    seg = car.trace_segments()[0]
    assert seg.inputs[0].origin == "user" and seg.inputs[0].value == 18000 and car.label == "Car"
    assert [(e.event_id, e.start_t, e.end_t) for e in tl.events] == [("car", 7, 8), ("gift", 9, 10)]
