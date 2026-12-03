"""Salary of a doctoral position (plan 07 A): a paid, fixed-term contract at the university.

The gross salary is a published scale (``doctoral_salaries``, per institution and year of the PhD, else the
national SNSF reference ``CH``), stepping up every 12 months from the start of the PhD. The scale is the actual
gross salary of the position (it states its own workload), so there is no salary draw and it is not scaled by a
workload. Net pay goes through the normal net-pay path of a salary item; the job group of the item has no
job-loss process (:attr:`SalarySpec.fixed_term`).
"""

from __future__ import annotations

import dataclasses
import math
from typing import Any

import numpy as np

from fintwin.engine.items import Item, SalarySpec
from fintwin.engine.trace import FORMULAS, TraceInput, TraceLayer, ref_input
from fintwin.events.base import EventSpec
from fintwin.reference.catalog import ReferenceMissing
from fintwin.reference.lookup import RefValue, lookup

NATIONAL = "CH"
MAX_YEAR = 4  # the table's last year stands for "fourth year and later"
YEAR_MONTHS = 12


def _scale_value(ctx: Any, institution_id: str, year: int, metric: str, warn: bool = True) -> RefValue | None:
    """Scale value of the institution, else the national one (``fallback_level = country``; warning once if ``warn``)."""
    keys = {"year_of_phd": str(year)}
    for geo in (institution_id, NATIONAL):
        try:
            ref = lookup("doctoral_salaries", metric, "value", {"geo": geo, **keys})
        except ReferenceMissing:
            continue
        ref = ctx.refs.note(ref)
        if geo == NATIONAL and institution_id != NATIONAL:
            ref = dataclasses.replace(ref, fallback_level="country")
            if warn:
                note = ("REFERENCE_FALLBACK", f"doctoral_salaries.{metric}: no published scale for {institution_id}; "
                                              "used the national reference (SNSF) for every year of the PhD")
                ref = dataclasses.replace(ref, warnings=(*ref.warnings, note))
                ctx.refs.note(ref)
        return ref
    return None


def doctoral_salary_item(event: EventSpec, ctx: Any, s: int, end: int) -> Item | None:
    """Salary item ``salary:<event_id>`` over months ``[s, end)``; None (with a warning) if no scale exists."""
    inst = event.params["institution_id"]
    T = ctx.T
    mu, sigma = np.zeros(T), np.zeros(T)
    layers: list[tuple[int, int, str, tuple[TraceInput, ...]]] = []
    for k, lo in enumerate(range(s, min(end, T), YEAR_MONTHS)):
        year = min(k + 1, MAX_YEAR)
        hi = min(lo + YEAR_MONTHS, end, T)
        ref = _scale_value(ctx, inst, year, "gross_annual_salary", warn=k == 0)
        if ref is None:
            ctx.warn("REFERENCE_MISSING", f"event '{event.id}': no doctoral salary scale for {inst} or "
                                          f"{NATIONAL}; the PhD has no salary")
            return None
        up = ctx.refs.uprate(ref, ctx.start_month, "wage")
        mu[lo:] = math.log(max(up.value, 1.0))
        # the published scale value is shown as published; its wage-index growth to the start month separately
        inputs = [ref_input(f"gross annual salary of the doctoral scale, year {year} of the PhD", ref)]
        if abs(up.uprating_factor - 1.0) > 1e-9:
            inputs.append(ref_input(f"scale value grown with the wage index from {ref.period} to {ctx.start_month}",
                                    ref, value=up.uprating_factor, unit="ratio"))
        workload = _scale_value(ctx, inst, year, "workload", warn=False)
        if workload is not None:
            inputs.append(ref_input("workload the scale states", workload))
        layers.append((lo, hi, FORMULAS["salary_doctoral"].format(year=year), tuple(inputs)))
    slot = ctx.next_job_slot()  # a fixed salary still takes a job slot (its group and net-pay path)
    item = ctx.new_item(f"salary:{event.id}", f"Salary: {event.label}", "income", "in", "salary", group=slot)
    item.salary = SalarySpec(slot=slot, mu_ln=mu, sigma_ln=sigma, workload=np.ones(T), netpays=[],
                             netpay_idx=np.zeros(T, dtype=int), anchor_t=0, known=True, start_t=s,
                             event_id=event.id, fixed_term=True)
    for lo, hi, formula, inputs in layers:
        item.layers.append(TraceLayer("base", lo, hi, formula, inputs))
    return item
