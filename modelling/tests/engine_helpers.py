"""Helpers of the engine tests: hand-made profiles (built with ``fintwin.profile.models``, no profile
builder) and small request builders. Imported by the ``test_*`` files of plan 03 §13."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from fintwin.engine.request import parse_request
from fintwin.profile.models import Profile

REPO_ROOT = Path(__file__).resolve().parents[2]
EXAMPLE_PROFILE = json.loads((REPO_ROOT / "contracts" / "examples" / "profile.example.json").read_text("utf-8"))
EXAMPLE_REQUEST = json.loads((REPO_ROOT / "contracts" / "examples" / "scenario-request.example.json")
                             .read_text("utf-8"))


def _set_stream(doc: dict, category: str, mean: float, sd: float | None = None) -> None:
    for cat in doc["categories"]:
        if cat["category"] == category:
            cat["stream"]["mean_chf"] = mean
            cat["stream"]["posterior"]["mu"] = mean
            if sd is not None:
                cat["stream"]["noise_sd_chf"] = sd
                cat["stream"]["posterior"]["beta"] = sd * sd * (cat["stream"]["posterior"]["alpha"] - 1)
            return
    raise KeyError(category)


def student_profile() -> Profile:
    """The example profile P00001 (student in Lausanne, overdrawn, support income CHF 1,176)."""
    return Profile.model_validate(copy.deepcopy(EXAMPLE_PROFILE))


def employed_profile(*, status: str = "employed", age: int = 30, canton: str = "VD", city: str | None = "lausanne",
                     cash: float = 8_000.0, saving: float = 0.0, buffer: float = 0.0, debts: list | None = None,
                     rooms: str = "2", income: float = 5_200.0, children: int = 0,
                     education: tuple[str, str | None, str | None] = ("master_uni", None, "business_economics"),
                     flexibility: int = 10, lifestyle_multiplier: float = 1.0,
                     planned_changes: list | None = None, income_ends: str | None = None) -> Profile:
    """An employed person (default: 30, Lausanne, net salary CHF 5,200, rent CHF 1,300)."""
    doc = copy.deepcopy(EXAMPLE_PROFILE)
    ctx = doc["context"]
    ctx.update({"age": age, "canton": canton, "city_id": city, "housing_rooms": rooms})
    ctx["household"] = {"adults": 1, "children": children}
    ctx["employment"] = {"status": status, "workload_pct": 100 if status in ("employed", "self_employed") else 0,
                         "occupation_id": "commercial_employee" if status == "employed" else None}
    ctx["education"] = {"highest_completed": education[0], "in_progress": education[1], "field_id": education[2]}
    doc["state"].update({"cash_chf": cash, "investments_chf": 0.0, "debts": debts or []})
    _set_stream(doc, "income_main", income, 60.0)
    _set_stream(doc, "rent", 1300.0, 5.0)
    _set_stream(doc, "health_insurance", 380.0, 3.0)
    for cat in doc["categories"]:
        if cat["category"] == "rent":
            cat["personal_factor"]["value"] = 1300.0 / 850.0
        if cat["category"] == "study_costs":
            cat["event"]["probability"] = 0.0
    doc["preferences"].update({
        "monthly_saving_chf": saving, "emergency_buffer_chf": buffer, "spending_flexibility_pct": flexibility,
        "lifestyle_multiplier": lifestyle_multiplier, "planned_changes": planned_changes or [],
        "income_ends_month": income_ends,
        "lifestyle_choice": {0: "keep_same", 1: "moderate", 1.5: "follow_income"}[lifestyle_multiplier]})
    return Profile.model_validate(doc)


def make_request(profile: Profile, tree: dict | None = None, *, n_paths: int = 300, horizon: int = 60,
                 seed: int = 0, **kw: Any) -> dict:
    """A request document for ``profile`` (default tree: no choices)."""
    doc = {"schema_version": "1.0.0", "profile_id": profile.profile_id, "horizon_months": horizon,
           "n_paths": n_paths, "seed": seed,
           "tree": tree or {"id": "root", "label": "Today", "events": [], "children": []}}
    doc.update(kw)
    return doc


def node(node_id: str, events: list | None = None, children: list | None = None, label: str | None = None) -> dict:
    return {"id": node_id, "label": label or node_id, "events": events or [], "children": children or []}


def event(event_id: str, template: str, offset: int, **params: Any) -> dict:
    return {"id": event_id, "template": template, "start_month_offset": offset, "params": params}


def request_for(profile: Profile, tree: dict, **kw: Any):
    """Parsed request for ``tree`` (validates it)."""
    return parse_request(make_request(profile, tree, **kw), profile)


def compile_tree(profile: Profile, tree: dict, branch_index: int = 1, **kw: Any):
    """``(timeline, request)`` of the ``branch_index``-th branch (0 = baseline) of ``tree``."""
    from fintwin.engine.request import enumerate_branches
    from fintwin.engine.timeline import compile_branch

    request = request_for(profile, tree, **kw)
    branch = enumerate_branches(request)[branch_index]
    return compile_branch(profile, branch, request), request


def codes(timeline) -> set[str]:
    return {c for c, _ in timeline.warnings}
