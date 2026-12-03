"""``change_workload`` (plan 03 §4.6): the active job's gross salary × new/old workload from the start month."""

from __future__ import annotations

from typing import Any

from fintwin.engine.trace import FORMULAS, TraceLayer, user_input
from fintwin.events.base import EventSpec, Modifier, ValidationContext

JOB_STATUSES = ("employed", "part_time", "self_employed")


def old_workload(ctx: Any, s: int) -> float:
    """Workload (%) before the change: the context's, else the profile's, else full time."""
    for value in (ctx.context_at(s).workload_pct, ctx.profile.context.employment.workload_pct):
        if value and value > 0:
            return float(value)
    return 100.0


def current_job_items(ctx: Any, s: int, *, include_paused: bool = False) -> list:
    """Income items of the profile's own job (``income_main`` and its bonus) if the person has one."""
    if ctx.profile.context.employment.status not in JOB_STATUSES:
        return []
    return [i for i in ctx.active_items(s, include_paused=include_paused) if i.group == "current"]


class ChangeWorkloadTemplate:
    id = "change_workload"

    def validate(self, params: dict, ctx: ValidationContext) -> dict:
        return params

    def compile(self, event: EventSpec, ctx: Any) -> list[Modifier]:
        s = event.start_t
        new = float(event.params["workload_pct"])
        salary = ctx.active_items(s, kind="salary", include_paused=True)
        current = current_job_items(ctx, s, include_paused=True)
        ctx.resolve_event(event)
        if not salary and not current:
            ctx.warn("NO_ACTIVE_JOB", f"event '{event.id}': there is no job to change the workload of in "
                                      f"{ctx.months[s]}; nothing changed")
            return []
        old = old_workload(ctx, s)
        factor = new / old
        inputs = (user_input("current workload", old, "%"), user_input("new workload", new, "%"))
        mods = [Modifier("set_context", None, s, None, {"changes": {"workload_pct": new}}, event_id=event.id)]
        for item in salary:  # a job started in this branch: gross × factor, net pay recomputed per path
            item.salary.workload[s:] = item.salary.workload[s:] * factor
            item.layers.append(TraceLayer("extra", s, ctx.T, FORMULAS["workload_salary"], inputs))
        has_group = ctx.profile.context.employment.status in ctx.cfg["job_loss_statuses"]
        for item in current:
            if has_group:  # employee: gross follows the factor in the step, net pay is recomputed
                layer = TraceLayer("extra", s, ctx.T, FORMULAS["workload_current"], inputs)
                mods.append(Modifier("scale", item.item_id, s, None, {"factor": 1.0, "layer": layer},
                                     event_id=event.id))
            else:  # self-employed: no pay model, income scaled by the factor (stated approximation)
                layer = TraceLayer("extra", s, ctx.T, FORMULAS["scale"].format(pct=(factor - 1.0) * 100.0), inputs)
                mods.append(Modifier("scale", item.item_id, s, None, {"factor": factor, "layer": layer},
                                     event_id=event.id))
        if has_group and current:
            ctx.workload_factor[s:] = ctx.workload_factor[s:] * factor
        return mods
