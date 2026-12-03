"""Trace segments as result JSON (plan 04 §7.1) and the expected path with its line items.

The engine builds the segments (``engine/trace.py``, ``engine/expected.py``) with month *indices*; this module
converts them to the ``trace_segment`` / ``line_item`` / ``expected_path`` shapes of the result contract.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from fintwin.engine.expected import ExpectedPath
from fintwin.engine.trace import TraceInput, TraceSegment


def r2(x: float) -> float:
    """Round to 2 decimals for serialisation (plan 00 §4); never ``-0.0``."""
    v = round(float(x), 2)
    return 0.0 if v == 0 else v


def r6(x: float) -> float:
    v = round(float(x), 6)
    return 0.0 if v == 0 else v


def input_json(i: TraceInput) -> dict[str, Any]:
    value = i.value if isinstance(i.value, str) else r6(i.value)
    return {"name": i.name, "value": value, "unit": i.unit, "origin": i.origin, "source_id": i.source_id,
            "fallback_level": i.fallback_level, "quality": i.quality}


def segment_json(seg: TraceSegment, months: list[str]) -> dict[str, Any]:
    """``from_month`` / ``to_month`` are inclusive (the last month the formula applies to)."""
    return {"from_month": months[seg.from_t], "to_month": months[seg.to_t - 1], "formula": seg.formula,
            "inputs": [input_json(i) for i in seg.inputs]}


def expected_path_json(expected: ExpectedPath, points: list[int]) -> dict[str, Any]:
    """The ``expected_path`` block at the output ``points`` (month indices).

    Balances are the value at each point. Line-item ``values`` are CHF/month: at monthly resolution the amount
    of that month; at yearly resolution the mean monthly amount over the months since the previous point, so
    that one-off items (tuition, moving) are not lost between sample points (plan 04 §7.1; stated in the
    report under questions for the owner).
    """
    months = expected.months
    lows = [0, *[p + 1 for p in points[:-1]]]
    line_items = []
    for li in expected.line_items:
        values = [r2(float(np.mean(li.values[lo:hi + 1]))) for lo, hi in zip(lows, points, strict=True)]
        line_items.append({
            "item_id": li.item_id, "label": li.label, "class": li.class_, "direction": li.direction,
            "values": values, "segments": [segment_json(s, months) for s in li.segments]})
    return {"months": [months[p] for p in points],
            "balances": {"cash": [r2(expected.cash[p]) for p in points],
                         "net_worth": [r2(expected.net_worth[p]) for p in points]},
            "line_items": line_items}
