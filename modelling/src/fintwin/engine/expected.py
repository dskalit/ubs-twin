"""Expected path: the explanation view of a branch (plan 03 §9).

``simulate_branch`` with one path and all four groups frozen (parameters at posterior means, salary z = 0,
macro at long-run means, shocks at their expectation), returned as line items per month with their trace
segments. It is **not** the median of the Monte Carlo (non-linear rules); results label it "expected path".
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from fintwin.engine.config import load_engine_config
from fintwin.engine.request import ScenarioRequest
from fintwin.engine.simulate import BranchRun, simulate_branch
from fintwin.engine.streams import GROUPS
from fintwin.engine.timeline import Timeline
from fintwin.engine.trace import (FORMULAS, TraceLayer, TraceSegment, config_input, profile_input, ref_input,
                                  user_input)
from fintwin.profile.models import Profile


@dataclass
class ExpectedLineItem:
    item_id: str
    label: str
    class_: str
    direction: str
    values: np.ndarray  # (T,) CHF/month
    segments: list[TraceSegment]


@dataclass
class ExpectedPath:
    months: list[str]
    cash: np.ndarray  # (T,)
    net_worth: np.ndarray  # (T,)
    line_items: list[ExpectedLineItem]
    run: BranchRun


def expected_path(profile: Profile, timeline: Timeline, request: ScenarioRequest) -> ExpectedPath:
    """The all-frozen single-path simulation of ``timeline`` with its traces (plan 03 §9)."""
    run = simulate_branch(profile, timeline, request, freeze=GROUPS, n_paths=1)
    items: list[ExpectedLineItem] = []
    for k, (iid, meta) in enumerate(zip(run.item_ids, run.item_meta, strict=True)):
        values = run.item_means[k]
        item = timeline.items.get(iid)
        if item is not None:
            segments = item.trace_segments(_applied_layers(run, profile, iid))
        else:
            segments = _synthetic_segments(iid, meta, timeline, profile, values)
        if not segments:
            continue
        items.append(ExpectedLineItem(iid, meta.label, meta.class_, meta.direction, values.copy(), segments))
    return ExpectedPath(list(run.months), run.cash[0].copy(), run.net_worth[0].copy(), items, run)


def _runs(values: np.ndarray, *, split_on_change: bool):
    """Runs ``(from_t, to_t, mean value)`` of consecutive months in which ``values`` differs from 1."""
    t, T = 0, len(values)
    while t < T:
        if abs(values[t] - 1.0) < 1e-9:
            t += 1
            continue
        end = t + 1
        while end < T and abs(values[end] - 1.0) >= 1e-9 and (
                not split_on_change or abs(values[end] - values[t]) < 1e-9):
            end += 1
        yield t, end, float(np.mean(values[t:end]))
        t = end


def _applied_layers(run, profile: Profile, item_id: str) -> tuple[TraceLayer, ...]:
    """Run-time layers of the expected path: every multiplier and cut that changed the item's amount, each
    with its value (plan 03 §7.4): the lifestyle factor, the flexibility cut, the credit-limit cut."""
    layers: list[TraceLayer] = []
    prefs = profile.preferences
    for kind in ("lifestyle", "flex", "credit_cut"):
        values = run.multipliers.get((item_id, kind))
        if values is None:
            continue
        for lo, hi, v in _runs(values, split_on_change=kind != "credit_cut"):
            if kind == "lifestyle":
                ratio = next((r for t0, r, _ in reversed(run.lifestyle_ratio) if t0 <= lo), float("nan"))
                formula = f" × lifestyle factor {v:.2f} (new income ÷ your income = {ratio:.2f})"
                inputs = (profile_input("new income ÷ your income (before limits)", ratio, "ratio"),
                          profile_input("lifestyle factor applied", v, "ratio"))
            elif kind == "flex":
                formula = (f" × {v:.2f}: your spending is cut by {prefs.spending_flexibility_pct} % while cash "
                           "is below your emergency buffer")
                inputs = (user_input("spending flexibility (answer)", prefs.spending_flexibility_pct, "%"),
                          user_input("emergency buffer (answer)", prefs.emergency_buffer_chf, "CHF"))
            else:
                formula = f" × {v:.2f}: flexible spending is cut because cash reached the credit limit"
                inputs = (config_input("credit limit", float(load_engine_config()["credit_limit_chf"]), "CHF",
                                       "placeholder"),
                          profile_input("share of the amount kept (mean over these months)", v, "ratio"))
            layers.append(TraceLayer("extra", lo, hi, formula, inputs))
    return tuple(layers)


def _synthetic_segments(iid: str, meta, tl: Timeline, profile: Profile, values: np.ndarray) -> list[TraceSegment]:
    nonzero = np.flatnonzero(values)
    if nonzero.size == 0:
        return []
    inputs = ()
    prefs = profile.preferences
    if iid == "saving":
        formula = FORMULAS["saving"]
        if tl.invest.segments:  # invest_monthly replaced the preference saving (plan 03 §4.6)
            return [TraceSegment(iid, meta.label, meta.class_, meta.direction, lo, hi, formula, seg_inputs)
                    for lo, hi, seg_inputs in tl.invest.segments]
        inputs = (user_input("monthly saving", prefs.monthly_saving_chf, "CHF/month"),
                  user_input("emergency buffer", prefs.emergency_buffer_chf, "CHF"))
    elif iid == "unfunded":
        inputs = (config_input("credit limit", float(load_engine_config()["credit_limit_chf"]), "CHF"),)
        formula = FORMULAS["unfunded"]
    else:
        inputs = tuple(i for i in tl.macro.inputs if "savings" in i.name or "overdraft" in i.name)
        formula = FORMULAS["interest"]
    return [TraceSegment(iid, meta.label, meta.class_, meta.direction, 0, tl.T, formula, inputs)]
