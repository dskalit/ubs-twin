"""``move`` (plan 03 §4.3, MVP: within Switzerland)."""

from __future__ import annotations

from typing import Any

import numpy as np

from fintwin.engine.errors import RequestError
from fintwin.engine.refs import city_info
from fintwin.engine.trace import FORMULAS, TraceLayer, ref_input, user_input
from fintwin.events.base import EventSpec, Modifier, ValidationContext


def move_modifiers(ctx: Any, event_id: str, from_t: int, city_id: str, housing_rooms: str | None,
                   moving_cost_chf: float | None, new_lease: bool) -> list[Modifier]:
    """Context change (city, canton, region, rooms, new-lease premium) and the one-off moving cost.

    Rent, health insurance and transport are recomputed from the context when the timeline is finished
    (plan 03 §7.3); tax and the job's great region follow the new canton.
    """
    info = city_info(city_id)
    if info is None:
        raise RequestError(f"unknown city '{city_id}'", "INVALID_PARAMS")
    premium = 0.0
    if new_lease:
        prem = ctx.refs.rule("new_lease_premium", info.canton)
        premium = prem.value if prem is not None else 0.0
    changes: dict[str, Any] = {"city_id": city_id, "canton": info.canton, "great_region": info.great_region,
                               "lease_premium": premium, "lease_event": event_id if new_lease else None}
    if housing_rooms is not None:
        changes["housing_rooms"] = housing_rooms
    mods = [Modifier("set_context", None, from_t, None, {"changes": changes}, event_id=event_id)]
    mods.append(_moving_cost(ctx, event_id, from_t, info.canton, moving_cost_chf))
    return mods


def _moving_cost(ctx: Any, event_id: str, t: int, canton: str, given: float | None) -> Modifier:
    item = ctx.new_item(f"moving_cost:{event_id}", "Moving cost", "decision_cost", "out", "schedule")
    amounts = np.zeros(ctx.T)
    if given is not None:
        amounts[t] = given
        layer = TraceLayer("base", t, t + 1, FORMULAS["one_off"].replace("the amount", "the moving cost"),
                           (user_input("moving cost", given, "CHF"),))
    else:
        ref = ctx.refs.rule("moving_cost_domestic", canton, ctx.start_month[:4])
        value = 0.0
        inputs = ()
        if ref is not None:
            up = ctx.refs.uprate(ref, ctx.start_month, "cpi")
            value = up.value
            inputs = (ref_input("domestic moving cost", up),)
        amounts[t] = value
        item.index = "price"
        layer = TraceLayer("base", t, t + 1, FORMULAS["moving_cost"], inputs)
    item.amounts = amounts
    item.layers.append(layer)
    return Modifier("add", item.item_id, t, t + 1, {"item": item}, event_id=event_id)


class MoveTemplate:
    id = "move"

    def validate(self, params: dict, ctx: ValidationContext) -> dict:
        return params

    def compile(self, event: EventSpec, ctx: Any) -> list[Modifier]:
        p = event.params
        mods = move_modifiers(ctx, event.id, event.start_t, p["city_id"], p.get("housing_rooms"),
                              p.get("moving_cost_chf"), bool(p.get("new_lease", True)))
        ctx.resolve_event(event)
        return mods
