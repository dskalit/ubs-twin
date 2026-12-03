"""``career_break`` (plan 03 §4.6): no job income, mode ``not_working`` and no job-loss process for a number of
months; the job resumes afterwards at the same salary position (same salary draw and streams)."""

from __future__ import annotations

from typing import Any

from fintwin.events.base import EventSpec, Modifier, ValidationContext
from fintwin.events.change_workload import current_job_items


class CareerBreakTemplate:
    id = "career_break"

    def validate(self, params: dict, ctx: ValidationContext) -> dict:
        return params

    def compile(self, event: EventSpec, ctx: Any) -> list[Modifier]:
        s = event.start_t
        e = s + int(event.params["duration_months"])
        end = min(e, ctx.T)
        ctx.resolve_event(event, e)
        items = [*ctx.active_items(s, kind="salary"), *current_job_items(ctx, s)]
        if not items:
            ctx.warn("NO_ACTIVE_JOB", f"event '{event.id}': there is no job to pause in {ctx.months[s]}; "
                                      "nothing changed")
            return []
        mods = [Modifier("remove", i.item_id, s, e, event_id=event.id) for i in items]
        for i in items:
            ctx.paused[i.item_id] = (s, end)
        mode = ctx.context_at(s).employment_mode
        mods.append(Modifier("set_context", None, s, None, {"changes": {"employment_mode": "not_working"}},
                             event_id=event.id))
        if e < ctx.T:  # back to the previous mode, unless a later event (studies, a new job) has changed it
            mods.append(Modifier("set_context", None, e, None, {"changes": {"employment_mode": mode},
                                                                  "only_if": {"employment_mode": "not_working"}},
                                 event_id=event.id))
        ctx.messages.append(f"Career break from {ctx.months[s]} for {event.params['duration_months']} months: no "
                            "salary and no unemployment insurance during the break; the job resumes afterwards at "
                            "the same salary position.")
        return mods
