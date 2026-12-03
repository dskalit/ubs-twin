"""``recurring_change`` (plan 03 §4.5): scale a profile category by a percentage, or add a monthly amount."""

from __future__ import annotations

from typing import Any

import numpy as np

from fintwin.engine.errors import RequestError
from fintwin.engine.trace import FORMULAS, TraceLayer, user_input
from fintwin.events.base import EventSpec, Modifier, ValidationContext


class RecurringChangeTemplate:
    id = "recurring_change"

    def validate(self, params: dict, ctx: ValidationContext) -> dict:
        if params["mode"] == "percent":
            if params["target"] == "new_item":
                raise RequestError(f"{ctx.where}: a percentage needs a spending category as target, not "
                                   "'new_item'", "INVALID_PARAMS")
            if not -100 <= params["value"] <= 200:
                raise RequestError(f"{ctx.where}: a percentage must be between -100 and 200, got "
                                   f"{params['value']}", "INVALID_PARAMS")
        return params

    def compile(self, event: EventSpec, ctx: Any) -> list[Modifier]:
        p = event.params
        s = event.start_t
        end = s + int(p["duration_months"]) if p.get("duration_months") else None
        ctx.resolve_event(event, end)
        if p["mode"] == "percent":
            return self._percent(event, ctx, s, end)
        return self._amount(event, ctx, s, end)

    def _percent(self, event: EventSpec, ctx: Any, s: int, end: int | None) -> list[Modifier]:
        p = event.params
        target = ctx.items.get(p["target"])
        if target is None:
            ctx.warn("RECURRING_TARGET_MISSING", f"event '{event.id}': category '{p['target']}' has no item "
                                                 "in this branch; nothing changed")
            return []
        lo, hi = ctx.window(s, end)
        layer = TraceLayer("extra", lo, hi, FORMULAS["scale"].format(pct=float(p["value"])),
                           (user_input(p["label"], float(p["value"]), "%"),))
        return [Modifier("scale", target.item_id, s, end, {"factor": 1.0 + float(p["value"]) / 100.0,
                                                           "layer": layer}, event_id=event.id)]

    def _amount(self, event: EventSpec, ctx: Any, s: int, end: int | None) -> list[Modifier]:
        p = event.params
        value = float(p["value"])
        if p["target"] == "new_item":
            direction, class_ = p.get("direction", "out"), None
        else:
            cat = next(c for c in ctx.profile.categories if c.category == p["target"])
            direction, class_ = cat.direction, cat.class_
        if value < 0:
            direction = "in" if direction == "out" else "out"
        class_ = class_ or ("income" if direction == "in" else "decision_cost")
        indexed = bool(p.get("indexed", True))
        item = ctx.new_item(f"recurring:{event.id}", p["label"], class_, direction, "fixed")
        lo, hi = ctx.window(s, end)
        item.amounts = np.full(ctx.T, abs(value))
        item.index = "price" if indexed else None
        formula = FORMULAS["recurring_fixed_indexed" if indexed else "recurring_fixed"]
        item.layers.append(TraceLayer("base", lo, hi, formula, (user_input(p["label"], abs(value), "CHF/month"),)))
        return [Modifier("add", item.item_id, s, end, {"item": item}, event_id=event.id)]
