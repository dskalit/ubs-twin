"""``start_studies`` (plan 03 §4.1)."""

from __future__ import annotations

from typing import Any

import numpy as np

from fintwin.engine.errors import RequestError, ScenarioError
from fintwin.engine.refs import institution
from fintwin.engine.items import Assumption, LifestyleChange
from fintwin.engine.trace import FORMULAS, TraceLayer, ref_input, user_input
from fintwin.events.base import EventSpec, Modifier, ValidationContext
from fintwin.events.doctoral_salary import doctoral_salary_item
from fintwin.events.move import move_modifiers
from fintwin.reference.catalog import ReferenceMissing
from fintwin.reference.lookup import lookup

SEMESTER_MONTHS = 6


def degree_key(level: str, inst_type: str) -> str:
    """Degree completed by ``level`` at an institution of type ``inst_type`` (plan 03 §4.1)."""
    if level == "phd":
        return "phd"
    return f"{level}_uas" if inst_type == "uas" else f"{level}_uni"


PHD_DEFAULT_SEMESTERS = 8
PHD_DURATION_SOURCE = "snsf_annex12_salary_bands_2026"

class StartStudiesTemplate:
    id = "start_studies"

    def validate(self, params: dict, ctx: ValidationContext) -> dict:
        if params.get("side_income_mode") == "fixed" and params.get("side_income_monthly_chf") is None:
            raise RequestError(f"{ctx.where}: side_income_monthly_chf is required when side_income_mode is "
                               "'fixed'", "INVALID_PARAMS")
        return params

    def compile(self, event: EventSpec, ctx: Any) -> list[Modifier]:
        p, s = event.params, event.start_t
        inst = institution(p["institution_id"])
        if inst is None:
            raise RequestError(f"event '{event.id}': unknown institution '{p['institution_id']}'", "INVALID_PARAMS")
        origin = p.get("student_origin", "resident")
        duration = self._duration(event, ctx, origin)
        e = s + SEMESTER_MONTHS * duration
        degree = degree_key(p["level"], inst["type"])
        cur = ctx.context_at(s)
        relocate = p["relocate"] if "relocate" in p else inst["city_id"] != cur.city_id
        rooms = p.get("housing_rooms") or ("room_in_shared_flat" if relocate and cur.adults == 1 else None)
        phd = p["level"] == "phd"
        # a PhD is a paid, fixed-term doctoral position (plan 07 A): mode "doctoral" instead of "student"
        mode = "doctoral" if phd else "student"
        mods: list[Modifier] = [
            Modifier("set_context", None, s, None, {"changes": {
                "employment_mode": mode, "education_in_progress": degree,
                "workload_pct": 100.0 if phd else 0.0}}, event_id=event.id)]
        mods += [Modifier("remove", i.item_id, s, None, event_id=event.id)
                 for i in ctx.active_items(s, kind="salary", include_paused=True)]
        mods += self._income(event, ctx, s, e)
        if phd:
            mods += self._doctoral_salary(event, ctx, s, e)
        mods += [Modifier("remove", i.item_id, s, None, event_id=event.id)
                 for i in ctx.active_items(s, class_="decision_cost") if i.category is not None]
        mods += self._tuition(event, ctx, origin, s, e)
        if relocate:
            mods += move_modifiers(ctx, event.id, s, inst["city_id"], rooms, None, True)
        elif rooms is not None:
            mods.append(Modifier("set_context", None, s, None, {"changes": {"housing_rooms": rooms}},
                                 event_id=event.id))
        if e < ctx.T:
            mods.append(Modifier("set_context", None, e, None, {"changes": {
                "education_completed": degree, "education_in_progress": None, "field_id": p["field_id"]}},
                                 event_id=event.id))
            mods.append(Modifier("set_context", None, e, None, {"changes": {"employment_mode": "not_working"},
                                                                  "only_if": {"employment_mode": mode}},
                                 event_id=event.id))
            if not any(ev.template == "start_job" and ev.start_t >= event.start_t
                       for ev in ctx.branch_events):
                ctx.warn("NO_JOB_AFTER_STUDIES", f"event '{event.id}': no job starts after the studies end in "
                                                 f"{ctx.months[e]}; only your current income continues")
        ctx.resolve_event(event, e)
        return mods

    def _duration(self, event: EventSpec, ctx: Any, origin: str) -> int:
        p = event.params
        if p.get("duration_semesters"):
            return int(p["duration_semesters"])
        if p["level"] == "phd":  # no typical PhD duration is published; the SNSF funding period is the default
            ctx.assume(Assumption("duration of the PhD (not given): the SNSF funding period of at most 4 years",
                                  PHD_DEFAULT_SEMESTERS, "semesters", "estimate", "reference", PHD_DURATION_SOURCE,
                                  (f"salary:{event.id}", f"tuition:{event.id}"),
                                  "SNSF Annex 12: doctoral positions are funded for at most 4 years"))
            return PHD_DEFAULT_SEMESTERS
        ref = ctx.refs.lookup("tuition", "typical_duration", "value",
                              {"institution_id": p["institution_id"], "level": p["level"], "student_origin": "all"},
                              drop=("student_origin",))
        if ref is None:
            raise ScenarioError(f"event '{event.id}': no typical duration known for {p['level']} at "
                                f"{p['institution_id']}; please give duration_semesters")
        return int(round(ref.value))

    def _doctoral_salary(self, event: EventSpec, ctx: Any, s: int, e: int) -> list[Modifier]:
        """The paid doctoral position: salary item from the published scale, lifestyle as for a new job."""
        item = doctoral_salary_item(event, ctx, s, e)
        if item is None:
            return []
        keep = event.params.get("side_income_mode") == "keep_current"
        ctx.lifestyle.append(LifestyleChange(s, item.item_id, keep, event.id))
        return [Modifier("add", item.item_id, s, e, {"item": item}, event_id=event.id)]

    def _income(self, event: EventSpec, ctx: Any, s: int, e: int) -> list[Modifier]:
        p = event.params
        mode = p.get("side_income_mode") or ("none" if p["level"] == "phd" else "keep_current")
        if mode == "keep_current":
            return []
        mods = [Modifier("remove", i.item_id, s, None, event_id=event.id)
                for i in ctx.active_items(s, include_paused=True) if i.group == "current"]
        if mode == "fixed":
            amount = float(p["side_income_monthly_chf"])
            item = ctx.new_item(f"side_income:{event.id}", "Income while studying", "income", "in", "fixed",
                                index="wage")
            item.amounts = np.full(ctx.T, amount)
            lo, hi = ctx.window(s, e)
            item.layers.append(TraceLayer("base", lo, hi, FORMULAS["side_income"],
                                          (user_input("income while studying", amount, "CHF/month"),)))
            mods.append(Modifier("add", item.item_id, s, e, {"item": item}, event_id=event.id))
        return mods

    def _tuition(self, event: EventSpec, ctx: Any, origin: str, s: int, e: int) -> list[Modifier]:
        p = event.params
        keys = {"institution_id": p["institution_id"], "level": p["level"], "student_origin": origin}
        fee = ctx.refs.lookup("tuition", "fee_per_semester", "value", keys)
        mods: list[Modifier] = []
        if fee is not None:
            up = ctx.refs.uprate(fee, ctx.start_month, "cpi")
            item = ctx.new_item(f"tuition:{event.id}", "Tuition", "decision_cost", "out", "schedule", index="price")
            item.amounts = np.zeros(ctx.T)
            for t in range(s, min(e, ctx.T), SEMESTER_MONTHS):
                item.amounts[t] = up.value
            lo, hi = ctx.window(s, e)
            item.layers.append(TraceLayer("base", lo, hi, FORMULAS["tuition"], (
                ref_input(f"tuition fee per semester ({p['institution_id']}, {p['level']}, {origin})", up),)))
            mods.append(Modifier("add", item.item_id, s, e, {"item": item}, event_id=event.id))
        mods += self._materials(event, ctx, s, e)
        return mods

    def _materials(self, event: EventSpec, ctx: Any, s: int, e: int) -> list[Modifier]:
        p = event.params
        try:
            ref = lookup("tuition", "study_material_monthly", ("value", "mean", "median"),
                         {"institution_id": p["institution_id"], "level": p["level"], "student_origin": "all"})
        except ReferenceMissing:
            ctx.assume(Assumption("study materials not included", "not included", "", "placeholder", "reference",
                                  None, (f"tuition:{event.id}",)))
            return []
        ref = ctx.refs.uprate(ctx.refs.note(ref), ctx.start_month, "cpi")
        item = ctx.new_item(f"study_material:{event.id}", "Study materials", "decision_cost", "out", "fixed",
                            index="price")
        item.amounts = np.full(ctx.T, ref.value)
        lo, hi = ctx.window(s, e)
        item.layers.append(TraceLayer("base", lo, hi, FORMULAS["recurring_fixed_indexed"],
                                      (ref_input("study material per month", ref),)))
        return [Modifier("add", item.item_id, s, e, {"item": item}, event_id=event.id)]
