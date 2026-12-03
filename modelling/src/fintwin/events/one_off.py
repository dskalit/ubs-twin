"""``one_off`` (plan 03 §4.4): a single amount in one month."""

from __future__ import annotations

from typing import Any

import numpy as np

from fintwin.engine.trace import FORMULAS, TraceLayer, user_input
from fintwin.events.base import EventSpec, Modifier, ValidationContext


class OneOffTemplate:
    id = "one_off"

    def validate(self, params: dict, ctx: ValidationContext) -> dict:
        return params

    def compile(self, event: EventSpec, ctx: Any) -> list[Modifier]:
        p = event.params
        direction = p.get("direction", "out")
        t = event.start_t
        item = ctx.new_item(f"one_off:{event.id}", p["label"], "income" if direction == "in" else "decision_cost",
                            direction, "schedule")
        item.amounts = np.zeros(ctx.T)
        item.amounts[t] = float(p["amount_chf"])
        item.layers.append(TraceLayer("base", t, t + 1, FORMULAS["one_off"],
                                      (user_input(p["label"], float(p["amount_chf"]), "CHF"),)))
        ctx.resolve_event(event, t + 1)
        return [Modifier("add", item.item_id, t, t + 1, {"item": item}, event_id=event.id)]
