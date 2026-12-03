"""Questionnaire answers -> profile fields (plan 01 §7).

Two parts: :func:`validate_answers` checks answers against ``contracts/questionnaire.json`` (type,
options, range) and ``questionnaire-answers.schema.json``; :func:`resolve` maps them, with dataset-mode
defaults, to ``context``, ``state``, ``goals`` and ``preferences``.
"""

from __future__ import annotations

import functools
import json
import re
from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any

from jsonschema import Draft202012Validator

from fintwin.profile.categorise import known_model_categories
from fintwin.profile.errors import ProfileInputError
from fintwin.profile.models import (
    Context,
    Debt,
    Education,
    Employment,
    Goal,
    Household,
    PlannedChange,
    Preferences,
    State,
    Warning_,
)
from fintwin.reference import catalog

if TYPE_CHECKING:
    from fintwin.profile.ingest import ProfileInputs

MONTH_RE = re.compile(r"^[0-9]{4}-(0[1-9]|1[0-2])$")
LIFESTYLE_MULTIPLIER = {"keep_same": 0, "moderate": 1, "follow_income": 1.5}
HOUSEHOLD_ADULTS_CHILDREN = {"single": (1, 0), "couple": (2, 0), "family": (2, 2), "shared_housing": (1, 0)}
HOUSING_BY_HOUSEHOLD = {"single": "1", "shared_housing": "room_in_shared_flat", "couple": "2", "family": "4"}
DEBT_TYPES = ("personal_loan", "student_loan", "car_loan", "credit_card", "mortgage", "other")
WORKLOAD_DEFAULT = {"employed": 100, "self_employed": 100, "part_time": 50}
REQUIRED_IN_UPLOAD = ("about.age", "about.canton", "about.employment_status", "money.cash_today_chf")


# --------------------------------------------------------------------------------------------
# validation against the contract
# --------------------------------------------------------------------------------------------

@functools.lru_cache(maxsize=1)
def _contracts() -> tuple[dict[str, dict], Draft202012Validator]:
    root = catalog.repo_root() / "contracts"
    with (root / "questionnaire.json").open(encoding="utf-8") as fh:
        questionnaire = json.load(fh)
    with (root / "questionnaire-answers.schema.json").open(encoding="utf-8") as fh:
        schema = json.load(fh)
    questions = {q["id"]: q for section in questionnaire["sections"] for q in section["questions"]}
    return questions, Draft202012Validator(schema)


def _options(question: dict[str, Any]) -> list[Any] | None:
    if "options" in question:
        return [o["value"] for o in question["options"]]
    source = question.get("options_source")
    if source == "catalog:cantons":
        return catalog.catalogue_ids("cantons")
    if source == "catalog:occupations":
        return catalog.catalogue_ids("occupations")
    if source == "catalog:fields_of_study":
        return catalog.catalogue_ids("fields_of_study")
    if source == "catalog:profile_categories":
        return list(known_model_categories())
    return None  # catalog:cities is not enforced: an unknown city only warns (CITY_UNKNOWN)


def _check_value(qid: str, question: dict[str, Any], value: Any) -> Any:
    kind = question["type"]
    label = f"answer {qid!r}"
    if kind in ("number", "currency"):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
            raise ProfileInputError(f"{label} must be a number")
        low, high = question.get("min"), question.get("max")
        if (low is not None and value < low) or (high is not None and value > high):
            raise ProfileInputError(f"{label} must be between {low} and {high}, got {value}")
        return value
    if kind == "month":
        if not isinstance(value, str) or not MONTH_RE.match(value):
            raise ProfileInputError(f"{label} must be a month YYYY-MM, got {value!r}")
        return value
    if kind == "boolean":
        if not isinstance(value, bool):
            raise ProfileInputError(f"{label} must be true or false")
        return value
    if kind == "text":
        if not isinstance(value, str) or not value.strip():
            raise ProfileInputError(f"{label} must be a non-empty text")
        return value.strip()
    if kind == "single_choice":
        options = _options(question)
        if options is None:
            if not isinstance(value, str):
                raise ProfileInputError(f"{label} must be text")
            return value
        match = [o for o in options if str(o) == str(value)]
        if not match:
            raise ProfileInputError(f"{label} must be one of {', '.join(map(str, options))}; got {value!r}")
        return match[0]
    if kind == "list":
        return _check_list(qid, question, value)
    raise ProfileInputError(f"{label}: unsupported question type {kind!r}")


def _check_list(qid: str, question: dict[str, Any], value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
        raise ProfileInputError(f"answer {qid!r} must be a list of objects")
    fields = {f["id"]: f for f in question["item_fields"]}
    items: list[dict[str, Any]] = []
    for position, item in enumerate(value, start=1):
        unknown = sorted(set(item) - set(fields))
        if unknown:
            raise ProfileInputError(f"answer {qid!r} item {position}: unknown field(s) {', '.join(unknown)}")
        clean: dict[str, Any] = {}
        for fid, spec in fields.items():
            raw = item.get(fid)
            if raw is None:
                if "default" in spec:
                    clean[fid] = spec["default"]
                elif spec.get("required"):
                    raise ProfileInputError(f"answer {qid!r} item {position}: {fid!r} is required")
                continue
            clean[fid] = _check_value(f"{qid}[{position}].{fid}", spec, raw)
        items.append(clean)
    return items


def validate_answers(raw: dict[str, Any], upload: bool = False) -> dict[str, Any]:
    """Validated ``{question_id: value}``; accepts the answers document or just its ``answers`` mapping.

    Unanswered (``None``) questions are dropped. Raises :class:`ProfileInputError` for unknown questions,
    wrong types, values outside the options or range, and (``upload=True``) missing required answers.
    """
    questions, validator = _contracts()
    if "answers" in raw and "schema_version" in raw:
        doc = raw
    else:
        doc = {"schema_version": "1.0.0", "answers": raw}
    errors = sorted(validator.iter_errors(doc), key=lambda e: list(e.path))
    if errors:
        raise ProfileInputError("invalid questionnaire answers: " + "; ".join(e.message for e in errors[:3]))
    clean: dict[str, Any] = {}
    for qid, value in sorted(doc["answers"].items()):
        if value is None:
            continue
        if qid not in questions:
            raise ProfileInputError(f"unknown question id {qid!r}")
        clean[qid] = _check_value(qid, questions[qid], value)
    if upload:
        missing = [q for q in REQUIRED_IN_UPLOAD if q not in clean]
        if missing:
            raise ProfileInputError("required answer(s) missing for an uploaded ledger: " + ", ".join(missing))
    return clean


# --------------------------------------------------------------------------------------------
# geography
# --------------------------------------------------------------------------------------------

@catalog.register_cache
@functools.lru_cache(maxsize=8)
def _geo_rows(directory: str) -> dict[str, dict[str, str]]:
    table = catalog._catalogue_table(directory, "geo")
    return {r["city_id"]: r for r in table.to_dict("records")}


def city_record(city_id: str) -> dict[str, str] | None:
    """Row of ``geo.csv`` for ``city_id`` (canton, premium_region, …), ``None`` if unknown."""
    return _geo_rows(str(catalog.reference_dir())).get(city_id)


def _locate(city: str | None, canton: str, warnings: list[Warning_]) -> tuple[str, str | None]:
    """``(canton, city_id | None)``; a city outside the catalogue or in another canton keeps the canton only."""
    if not city:
        return canton, None
    key = catalog.resolve_city(city, canton)
    row = city_record(key.code) if key.level == "city" else None
    if row is None:
        warnings.append(Warning_(code="CITY_UNKNOWN", category="rent", message=(
            f"city {city!r} is not in the reference catalogue; the canton {canton} is used")))
        return canton, None
    if row["canton"] != canton:
        warnings.append(Warning_(code="CITY_UNKNOWN", category="rent", message=(
            f"city {row['name']!r} is in canton {row['canton']}, not {canton}; the canton {canton} is used")))
        return canton, None
    return canton, row["city_id"]


# --------------------------------------------------------------------------------------------
# mapping answers -> profile fields
# --------------------------------------------------------------------------------------------

@dataclass
class Resolved:
    """Result of :func:`resolve`."""

    context: Context
    state: State
    goals: list[Goal]
    preferences: Preferences
    observations: dict[str, float] = field(default_factory=dict)  # used only when n = 0 (plan 01 §3.3)
    warnings: list[Warning_] = field(default_factory=list)


def _profile_defaults() -> dict[str, Any]:
    return catalog.load_config_file("profile_defaults")


def _whole_years(start: date, end: date) -> int:
    years = end.year - start.year - ((end.month, end.day) < (start.month, start.day))
    return max(years, 0)


def dataset_age(profile_row: dict[str, Any], as_of_month: str) -> int:
    """Dataset default age: ``age_at_start`` + whole years between the file's ``as_of_date`` and ``as_of_month``."""
    start = date.fromisoformat(profile_row["as_of_date"])
    return int(profile_row["age_at_start"]) + _whole_years(
        start, date(int(as_of_month[:4]), int(as_of_month[5:]), 1))


def _context(inputs: ProfileInputs, as_of_month: str, warnings: list[Warning_]) -> Context:
    a = inputs.answers
    rec = inputs.dataset.profile if inputs.dataset else {}
    household_type = rec.get("household_type", "single")
    status = a.get("about.employment_status", rec.get("employment_status"))
    if status is None:
        raise ProfileInputError("employment status is unknown: answer 'about.employment_status'")
    if "about.age" in a:
        age = int(a["about.age"])
    else:
        age = dataset_age(rec, as_of_month)
    canton = a.get("about.canton", rec.get("canton"))
    if canton is None:
        raise ProfileInputError("canton is unknown: answer 'about.canton'")
    city = a["about.city"] if "about.city" in a else rec.get("city")
    canton, city_id = _locate(city, canton, warnings)
    adults_default, children_default = HOUSEHOLD_ADULTS_CHILDREN[household_type] if rec else (1, 0)
    adults = int(a.get("about.household_adults", adults_default))
    children = int(a.get("about.household_children", children_default))
    if "about.housing_rooms" in a:
        rooms = str(a["about.housing_rooms"])
    elif rec:
        rooms = HOUSING_BY_HOUSEHOLD[household_type]
    else:
        rooms = "4" if children > 0 else ("2" if adults > 1 else "1")
        warnings.append(Warning_(code="ASSUMPTION", category="rent", message=(
            f"no answer about the home: assumed {rooms} room(s) from the household size")))
    student = rec.get("employment_status") == "student" if rec else False
    completed = a.get("about.education_completed", "matura" if student else "unknown")
    in_progress = a["about.education_in_progress"] if "about.education_in_progress" in a else (
        "bachelor_uni" if student else None)
    return Context(
        age=age, canton=canton, city_id=city_id, country=rec.get("country", "CH"),
        household=Household(adults=adults, children=children), housing_rooms=rooms,
        employment=Employment(status=status, workload_pct=float(a.get(
            "about.workload_pct", WORKLOAD_DEFAULT.get(status, 0))), occupation_id=a.get("about.occupation_id")),
        education=Education(highest_completed=completed, in_progress=None if in_progress == "none" else in_progress,
                            field_id=a.get("about.education_field")))


def _cash(inputs: ProfileInputs, as_of_month: str, net_through_chf: float) -> float:
    a = inputs.answers
    if "money.cash_today_chf" in a:
        return float(a["money.cash_today_chf"])
    record = inputs.dataset
    if record is None:
        raise ProfileInputError("required answer missing for an uploaded ledger: money.cash_today_chf")
    if as_of_month in record.cash_by_month:
        return float(record.cash_by_month[as_of_month])
    return float(record.opening_cash_chf + net_through_chf)


def _debts(inputs: ProfileInputs) -> list[Debt]:
    pid = inputs.profile_id
    if "money.debts" in inputs.answers:
        return [Debt(debt_id=f"D-{pid}-{i:02d}", type=d["type"], principal_chf=float(d["principal_chf"]),
                     annual_interest_rate=float(d["annual_interest_rate"]) / 100.0,
                     monthly_payment_chf=float(d["monthly_payment_chf"]))
                for i, d in enumerate(inputs.answers["money.debts"], start=1)]
    if inputs.dataset is None:
        return []
    return [Debt(debt_id=str(r["liability_id"]),
                 type=r["liability_type"] if r["liability_type"] in DEBT_TYPES else "other",
                 principal_chf=float(r["opening_principal_chf"]), annual_interest_rate=float(r["annual_interest_rate"]),
                 monthly_payment_chf=float(r["monthly_payment_chf"]))
            for r in sorted(inputs.dataset.liabilities, key=lambda r: str(r["liability_id"]))]


def _goals(inputs: ProfileInputs) -> list[Goal]:
    pid = inputs.profile_id
    if "goals.list" in inputs.answers:
        return [Goal(goal_id=f"G-{pid}-{i:02d}", name=g["name"], type=g["type"], target_chf=float(g["target_chf"]),
                     target_month=g["target_month"], priority=g.get("priority", "medium"))
                for i, g in enumerate(inputs.answers["goals.list"], start=1)]
    if inputs.dataset is None:
        return []
    type_map = _profile_defaults()["goal_type_map"]
    return [Goal(goal_id=str(r["goal_id"]), name=str(r["goal_name"]), type=type_map.get(r["goal_name"], "other"),
                 target_chf=float(r["target_amount_chf"]), target_month=str(r["target_date"])[:7],
                 priority=r["priority"])
            for r in sorted(inputs.dataset.goals, key=lambda r: str(r["goal_id"])) if float(r["target_amount_chf"]) > 0]


def _preferences(inputs: ProfileInputs) -> Preferences:
    a = inputs.answers
    choice = a.get("habits.lifestyle_when_income_rises", "moderate")
    changes = [PlannedChange(category=c["category"], change_pct=float(c["change_pct"]), from_month=c["from_month"],
                             confidence=c.get("confidence", "medium"))
               for c in a.get("habits.planned_changes", [])]
    changes.sort(key=lambda c: (c.from_month, c.category))
    return Preferences(
        lifestyle_choice=choice, lifestyle_multiplier=LIFESTYLE_MULTIPLIER[choice],
        spending_flexibility_pct=int(a.get("habits.spending_flexibility_pct", 10)),
        emergency_buffer_chf=float(a.get("habits.emergency_buffer_chf", 0)), planned_changes=changes,
        monthly_saving_chf=float(a.get("habits.monthly_saving_chf", 0)),
        risk_tolerance=a.get("habits.risk_tolerance", "medium"), income_ends_month=a.get("money.income_ends_month"))


def resolve(inputs: ProfileInputs, as_of_month: str, net_through_chf: float = 0.0) -> Resolved:
    """Map answers (with dataset-mode defaults) to the profile fields of plan 01 §7.

    ``net_through_chf`` is the signed ledger total up to ``as_of_month``; it only serves the fallback
    ``opening balance + net`` for current cash when no closing balance exists.
    """
    warnings: list[Warning_] = []
    context = _context(inputs, as_of_month, warnings)
    a = inputs.answers
    investments = float(a["money.investments_chf"]) if "money.investments_chf" in a else (
        inputs.dataset.investments_chf if inputs.dataset else 0.0)
    state = State(cash_chf=_cash(inputs, as_of_month, net_through_chf), investments_chf=investments, debts=_debts(inputs))
    observations = {name: float(a[qid]) for name, qid in
                    (("income_main", "money.monthly_net_income_chf"), ("rent", "money.monthly_rent_chf")) if qid in a}
    return Resolved(context=context, state=state, goals=_goals(inputs), preferences=_preferences(inputs),
                    observations=observations, warnings=warnings)
