"""Registry of event templates (plan 03 §4). Phase 3 templates are not implemented yet."""

from __future__ import annotations

from fintwin.engine.errors import RequestError
from fintwin.events.base import EventTemplate, event_catalog


def _templates() -> dict[str, EventTemplate]:
    from fintwin.events.buy_home import BuyHomeTemplate
    from fintwin.events.career_break import CareerBreakTemplate
    from fintwin.events.change_workload import ChangeWorkloadTemplate
    from fintwin.events.invest_monthly import InvestMonthlyTemplate
    from fintwin.events.move import MoveTemplate
    from fintwin.events.one_off import OneOffTemplate
    from fintwin.events.recurring_change import RecurringChangeTemplate
    from fintwin.events.start_job import StartJobTemplate
    from fintwin.events.start_studies import StartStudiesTemplate

    return {t.id: t for t in (StartStudiesTemplate(), StartJobTemplate(), MoveTemplate(), OneOffTemplate(),
                              RecurringChangeTemplate(), ChangeWorkloadTemplate(), CareerBreakTemplate(),
                              InvestMonthlyTemplate(), BuyHomeTemplate())}


_CACHE: dict[str, EventTemplate] = {}


def get_template(template_id: str) -> EventTemplate:
    """The template implementation; raises :class:`RequestError` (UNKNOWN_TEMPLATE) if it is not known or
    not implemented in this phase."""
    if not _CACHE:
        _CACHE.update(_templates())
    if template_id in _CACHE:
        return _CACHE[template_id]
    phase = event_catalog().get(template_id, {}).get("phase")
    if phase is not None:
        raise RequestError(f"template '{template_id}' is planned for phase {phase} and not available yet",
                           "UNKNOWN_TEMPLATE")
    raise RequestError(f"unknown template '{template_id}'", "UNKNOWN_TEMPLATE")


def implemented_templates() -> list[str]:
    get_template("move")
    return sorted(_CACHE)
