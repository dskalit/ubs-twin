"""Sources and assumptions lists of the result (plan 04 §7.2).

``sources``: every ``source_id`` used in a trace of any branch (trace inputs of the compiled timeline and of
the expected path, macro inputs, engine assumptions), with the citation string of plan 02 §3.1, url, quality
and licence. ``assumptions``: every input with quality ``estimate`` / ``placeholder`` or origin ``config`` plus
the engine's own assumption list, with the items it is used in.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from fintwin.engine.timeline import Timeline
from fintwin.engine.trace import TraceInput, TraceSegment, clip_note
from fintwin.explain.trace import r6, with_index_inputs
from fintwin.reference.catalog import PLACEHOLDER_SOURCE_ID, ReferenceMissing
from fintwin.reference.citation import citation, get_source

#: worst to best; a source is shown with the least reliable quality of the inputs that use it
QUALITY_RANK = {"placeholder": 0, "estimate": 1, "official_derived": 2, "official": 3}


@dataclass(frozen=True)
class UsedInput:
    """A trace input together with the line item it was used in."""

    input: TraceInput
    used_in: str


def used_inputs(timelines: Iterable[Timeline], expected_segments: Iterable[Iterable[TraceSegment]] = ()
                ) -> list[UsedInput]:
    """All trace inputs of the given timelines (compile-time traces of every item, macro inputs) and the extra
    segments of the expected paths (run-time layers such as the lifestyle factor). Segments that apply the
    price or wage index include the index inputs, as in the result's traces."""
    out: list[UsedInput] = []
    timelines = list(timelines)
    expected = list(expected_segments)
    for tl in timelines:
        macro = tl.macro.inputs
        for seg in tl.trace_segments():
            out += [UsedInput(i, seg.label) for i in with_index_inputs(seg, macro).inputs]
        out += [UsedInput(i, "Inflation, wages, interest and returns") for i in macro]
    for tl, segments in zip(timelines, expected, strict=False):
        for seg in segments:
            out += [UsedInput(i, seg.label) for i in with_index_inputs(seg, tl.macro.inputs).inputs]
    return out


def collect_sources(used: list[UsedInput], extra_source_ids: Iterable[tuple[str, str | None]] = ()
                    ) -> tuple[list[dict[str, Any]], list[tuple[str, str]]]:
    """``(sources, problems)``: the source list sorted by id and ``(code, message)`` for unknown ids.
    ``extra_source_ids`` are ``(source_id, quality)`` pairs from engine assumptions."""
    quality: dict[str, int] = {}

    def add(source_id: str | None, q: str | None) -> None:
        if not source_id:
            return
        rank = QUALITY_RANK.get(q or "estimate", 1)
        quality[source_id] = min(quality.get(source_id, rank), rank)

    for u in used:
        add(u.input.source_id, u.input.quality)
    for sid, q in extra_source_ids:
        add(sid, q)
    sources, problems = [], []
    names = {v: k for k, v in QUALITY_RANK.items()}
    for sid in sorted(quality):
        q = "placeholder" if sid == PLACEHOLDER_SOURCE_ID else names[quality[sid]]
        try:
            src = get_source(sid)
            sources.append({"source_id": sid, "citation": citation(sid), "url": src.url, "quality": q,
                            "license": src.license or "n/a"})
        except ReferenceMissing:
            problems.append(("SOURCE_UNKNOWN", f"source_id '{sid}' is used in a trace but is not in sources.csv"))
            sources.append({"source_id": sid, "citation": f"{sid} (not in sources.csv)", "url": "", "quality": q,
                            "license": "n/a"})
    return sources, problems


HAZARD_PREFIX = "monthly job-loss hazard"
HAZARD_NOTE = ", upper bound (counts every new registration with the unemployment insurance)"


def _deductible_rows(timelines: list[Timeline]) -> list[tuple]:
    """Defaults used instead of an answer: the health-insurance deductible (the questionnaire has no question
    yet, ``profile_defaults.json``), for every branch that has a health-insurance item."""
    from fintwin.reference import catalog

    items = [tl.items["health_insurance"] for tl in timelines if "health_insurance" in tl.items]
    if not items:
        return []
    defaults = catalog.load_config_file("profile_defaults")["health_deductible_chf"]
    children = any(c.children > 0 for tl in timelines if "health_insurance" in tl.items for c in tl.contexts)
    rows = [("health insurance deductible of adults and young adults (default, not asked)", defaults["adult"])]
    if children:
        rows.append(("health insurance deductible of children (default, not asked)", defaults["child"]))
    return [(name, float(v), "CHF", "config", "config", None, items[0].label) for name, v in rows]


def collect_assumptions(used: list[UsedInput], timelines: Iterable[Timeline]) -> list[dict[str, Any]]:
    """Inputs the user should check (plan 04 §7.2): quality ``estimate`` / ``placeholder`` or origin ``config``
    whatever the origin of the item, the job-loss hazard (an upper bound), defaults used instead of an answer
    (health deductible) and the engine's assumptions (e.g. "study materials not included"). Identical entries
    are merged and their ``used_in`` lists joined; the list is sorted by (name, value, unit)."""
    timelines = list(timelines)
    merged: dict[tuple, set[str]] = {}
    notes: dict[tuple, str | None] = {}
    worst: dict[tuple, str] = {}
    order = {"placeholder": 0, "estimate": 1, "config": 2}

    def add(name: str, value: float | str, unit: str, quality: str, origin: str, source_id: str | None,
            used_in: Iterable[str], source_note: str | None = None) -> None:
        origin = origin if origin in ("reference", "rule", "config") else "config"
        key = (name, value if isinstance(value, str) else r6(value), unit, origin, source_id)
        merged.setdefault(key, set()).update(used_in)
        if source_note and not notes.get(key):
            notes[key] = source_note
        if key not in worst or order[quality] < order[worst[key]]:
            worst[key] = quality  # the same input listed with several qualities: show the least reliable

    for u in used:
        i = u.input
        if i.name.startswith(HAZARD_PREFIX):
            add(i.name + HAZARD_NOTE, i.value, i.unit, "placeholder" if i.quality == "placeholder" else "estimate",
                i.origin, i.source_id, [u.used_in], i.source_note)
        elif i.quality in ("estimate", "placeholder") or i.origin == "config":
            add(i.name, i.value, i.unit, i.quality if i.quality in ("estimate", "placeholder") else "config",
                i.origin, i.source_id, [u.used_in], i.source_note)
    for name, value, unit, quality, origin, source_id, used_in in _deductible_rows(timelines):
        add(name, value, unit, quality, origin, source_id, [used_in])
    for tl in timelines:
        for a in tl.assumptions:
            add(a.name, a.value, a.unit, a.quality, a.origin, a.source_id, a.used_in, clip_note(a.source_note))
    rows = [{"name": k[0], "value": k[1], "unit": k[2], "quality": worst[k], "origin": k[3], "source_id": k[4],
             "source_note": notes.get(k), "used_in": sorted(v)} for k, v in merged.items()]
    return sorted(rows, key=lambda r: (r["name"], str(r["value"]), r["unit"], r["quality"], r["origin"]))
