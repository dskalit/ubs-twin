"""``invest_monthly`` (plan 03 §4.6): a fixed monthly amount moves from cash to investments from the start month,
replacing the preference saving; returns follow ``macro.csv`` ``portfolio_return_<risk_tolerance>``."""

from __future__ import annotations

from typing import Any

from fintwin.events.base import EventSpec, Modifier, ValidationContext


class InvestMonthlyTemplate:
    id = "invest_monthly"

    def validate(self, params: dict, ctx: ValidationContext) -> dict:
        return params

    def compile(self, event: EventSpec, ctx: Any) -> list[Modifier]:
        p = event.params
        ctx.invest_changes.append((event.start_t, float(p["amount_chf"]), p.get("risk_tolerance", "medium"),
                                   event.id))
        ctx.resolve_event(event)
        return []  # saving and returns are built from ctx.invest_changes when the timeline is finished
