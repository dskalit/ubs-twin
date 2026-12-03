"""Expected path: the explanation view of a branch (plan 03 §9).

``simulate_branch`` with one path and all four groups frozen (parameters at posterior means, salary z = 0,
macro at long-run means, shocks at their expectation), returned as line items per month with their trace
segments. It is **not** the median of the Monte Carlo (non-linear rules); results label it "expected path".
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from fintwin.engine.request import ScenarioRequest
from fintwin.engine.simulate import BranchRun, simulate_branch
from fintwin.engine.streams import GROUPS
from fintwin.engine.timeline import Timeline
from fintwin.engine.trace import FORMULAS, TraceSegment, config_input, ref_input, user_input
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
            segments = item.trace_segments()
        else:
            segments = _synthetic_segments(iid, meta, timeline, profile, values)
        if not segments:
            continue
        items.append(ExpectedLineItem(iid, meta.label, meta.class_, meta.direction, values.copy(), segments))
    return ExpectedPath(list(run.months), run.cash[0].copy(), run.net_worth[0].copy(), items, run)


def _synthetic_segments(iid: str, meta, tl: Timeline, profile: Profile, values: np.ndarray) -> list[TraceSegment]:
    nonzero = np.flatnonzero(values)
    if nonzero.size == 0:
        return []
    inputs = ()
    prefs = profile.preferences
    if iid == "saving":
        inputs = (user_input("monthly saving", prefs.monthly_saving_chf, "CHF/month"),
                  user_input("emergency buffer", prefs.emergency_buffer_chf, "CHF"))
        formula = FORMULAS["saving"]
    elif iid == "unfunded":
        from fintwin.engine.config import load_engine_config
        inputs = (config_input("credit limit", float(load_engine_config()["credit_limit_chf"]), "CHF"),)
        formula = FORMULAS["unfunded"]
    else:
        inputs = tuple(i for i in tl.macro.inputs if "savings" in i.name or "overdraft" in i.name)
        formula = FORMULAS["interest"]
    return [TraceSegment(iid, meta.label, meta.class_, meta.direction, 0, tl.T, formula, inputs)]
