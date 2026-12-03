"""Trace segments: formula + inputs (+ source ids) explaining one line item over a span of months
(plan 04 §7.1). Segments here use month *indices* ``[from_t, to_t)``; the result assembly converts them."""

from __future__ import annotations

from dataclasses import dataclass

from fintwin.reference.lookup import LogNormalRef, RefValue

#: Fixed formula texts (plan 04 §7.1: no free text generation). {…} placeholders are filled by callers.
FORMULAS = {
    "profile_stream_in": "your typical monthly amount (posterior mean) × wage index",
    "profile_stream_out": "your typical monthly amount (posterior mean) × price index",
    "profile_event_out": "chance per eligible month × typical size × price index",
    "profile_event_in": "chance per eligible month × typical size × wage index",
    "context_before": "your own typical monthly amount × price index (your place and housing are unchanged)",
    "context_after": "reference value for the new context × your personal factor × price index",
    "context_after_default": "reference value for the new context × 1.0 (no personal factor available) × price index",
    "rent_new_lease": " × (1 + new-lease premium)",
    "salary_graduate": "net pay of a graduate job: gross (reference salary for degree and field, regional wage level) − social contributions − tax",
    "salary_occupation": "net pay of the occupation: gross (reference salary for the job's great region) − social contributions − tax",
    "salary_doctoral": "net pay of a doctoral position: gross from the published salary scale (year {year} of the PhD, indexed with wages like every salary) − social contributions − tax",
    "salary_known": "net pay of the offered salary: gross (your offer, then the typical pay progression of the job at your offer's position in the pay range) − social contributions − tax",
    "benefit": "unemployment benefit: replacement rate × last gross monthly salary × (1 − tax rate), for the months you are unemployed",
    "tuition": "tuition fee per semester × price index, paid every 6 months",
    "moving_cost": "moving cost (reference rule) × price index",
    "one_off": "the amount you entered, in the month you chose",
    "recurring_fixed": "the monthly amount you entered",
    "recurring_fixed_indexed": "the monthly amount you entered × price index",
    "side_income": "the monthly income you entered while studying × wage index",
    "debt_payment": "monthly payment of your debt (until it is repaid)",
    "saving": "your monthly saving moved from cash to investments when cash exceeds buffer + saving",
    "interest": "interest on cash (savings rate if positive, overdraft rate if negative) and on debts",
    "unfunded": "funding gap, e.g. family support or a study loan",
    "lifestyle": " × lifestyle factor (net income ratio ^ income elasticity × your lifestyle preference)",
    "planned": " × planned change (your answer)",
    "scale": " × (1 + {pct:g} %)",
    "workload_salary": " × workload change (new workload ÷ current workload)",
    "workload_current": " × net pay at the new workload ÷ net pay at the current workload (same tax and contribution rules)",
    "career_break": "no salary during the career break; the job resumes at the same salary position afterwards",
    "down_payment": "the own funds you put into the home, paid from cash in the purchase month (cash becomes home equity); equity and affordability are checked against the bank rules listed",
    "mortgage_interest": "mortgage balance × mortgage interest rate (rate for the chosen product, held constant)",
    "mortgage_amortisation": "linear repayment of the mortgage down to the target share of the home price within the amortisation period",
    "home_maintenance": "home value × yearly maintenance rate ÷ 12 (price index since the purchase)",
}


@dataclass(frozen=True)
class TraceInput:
    """One input of a formula; fields as in ``scenario-result.schema.json`` ``trace_input``."""

    name: str
    value: float | str
    unit: str
    origin: str  # profile | reference | user | rule | config
    source_id: str | None = None
    fallback_level: str | None = None
    quality: str | None = None
    source_note: str | None = None  # where to find the number in the official publication (reference rows' notes)


@dataclass(frozen=True)
class TraceSegment:
    """A formula with its inputs over months ``[from_t, to_t)`` of one item."""

    item_id: str
    label: str
    class_: str
    direction: str
    from_t: int
    to_t: int
    formula: str
    inputs: tuple[TraceInput, ...]


@dataclass(frozen=True)
class TraceLayer:
    """A building block of an item's trace. ``base`` layers replace each other (the latest covering a month
    wins); ``extra`` layers add a suffix to the formula and their inputs to the base's."""

    kind: str  # base | extra
    from_t: int
    to_t: int
    formula: str
    inputs: tuple[TraceInput, ...]


NOTE_MAX_CHARS = 400


def clip_note(note: str | None) -> str | None:
    """A reference row's ``notes`` as ``source_note``: None if empty, cut to 400 characters with "…"."""
    note = (note or "").strip()
    if not note:
        return None
    return note if len(note) <= NOTE_MAX_CHARS else note[:NOTE_MAX_CHARS - 1].rstrip() + "…"


def ref_input(name: str, ref: RefValue, value: float | None = None, unit: str | None = None, *,
              fallback_level: str | None = None, quality: str | None = None) -> TraceInput:
    """Trace input from a reference value (origin ``rule`` for the rules table). Use this helper for every
    input that comes from a reference row: it carries ``source_id`` and ``source_note`` (the row's notes).
    ``fallback_level`` / ``quality`` override those of ``ref`` (for values derived from several lookups)."""
    return TraceInput(
        name=name, value=float(ref.value if value is None else value), unit=unit or ref.unit,
        origin="rule" if ref.table == "rules" else "reference", source_id=ref.source_id,
        fallback_level=fallback_level or ref.fallback_level, quality=quality or ref.quality,
        source_note=clip_note(ref.note),
    )


#: statistics of a published distribution, in the order they are listed in a trace
PUBLISHED_STATS = (("p10", "10th percentile"), ("p25", "25th percentile"), ("median", "median"),
                   ("p75", "75th percentile"), ("p90", "90th percentile"))


def published_inputs(what: str, dist: LogNormalRef) -> list[TraceInput]:
    """The figures as published in the table behind ``dist`` (not uprated), one input each: median and the
    quartiles (or deciles) that exist in the table, with ``source_id`` and ``source_note``. If the table has no
    quartiles or deciles for the row, only the median is listed and an extra text input says so. Trace only: the
    simulation uses ``dist``, not these inputs. ``what`` e.g. "graduate salary, 1 year after graduation"."""
    by_stat = {r.stat: r for r in dist.refs}
    out = [ref_input(f"published {label} ({what})", by_stat[stat])
           for stat, label in PUBLISHED_STATS if stat in by_stat]
    if len(by_stat) == 1:  # median only
        med = by_stat["median"]
        out.append(TraceInput(f"published quartiles ({what})", "not in the table", "", "reference", med.source_id,
                              med.fallback_level, med.quality, clip_note(med.note)))
    return out


def profile_input(name: str, value: float | str, unit: str) -> TraceInput:
    return TraceInput(name=name, value=value, unit=unit, origin="profile")


def user_input(name: str, value: float | str, unit: str) -> TraceInput:
    return TraceInput(name=name, value=value, unit=unit, origin="user")


def config_input(name: str, value: float | str, unit: str, quality: str | None = None) -> TraceInput:
    return TraceInput(name=name, value=value, unit=unit, origin="config", quality=quality)
