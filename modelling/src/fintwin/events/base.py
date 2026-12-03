"""Event template protocol, modifiers and parameter validation against ``contracts/event-catalog.json``
(plan 03 §4, §5.2)."""

from __future__ import annotations

import functools
import json
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from fintwin.engine.errors import RequestError
from fintwin.reference import catalog

#: ``options_source: "catalog:<kind>"`` -> catalogue table (``profile_categories`` comes from the profile)
KIND_TABLE = {"cantons": "cantons", "cities": "geo", "fields_of_study": "fields_of_study",
              "occupations": "occupations", "institutions": "institutions", "countries": "countries"}

OPS = ("add", "remove", "scale", "replace", "set_context")


@dataclass(frozen=True)
class EventSpec:
    """An event of a branch. ``start_t`` = months after the request's ``start_month``."""

    id: str
    template: str
    label: str
    start_t: int
    params: dict[str, Any]


@dataclass(frozen=True)
class Modifier:
    """``(op, item_id, from_t, to_t, payload, trace)`` of plan 03 §5.2. ``to_t`` None = until the horizon.

    Payloads: ``add``/``replace``: ``{"item": Item}``; ``remove``: ``{}``; ``scale``: ``{"factor": float,
    "layer": TraceLayer | None}``; ``set_context``: ``{"changes": dict, "only_if": dict}``.
    ``trace`` holds the layers the modifier contributes.
    """

    op: str
    item_id: str | None
    from_t: int
    to_t: int | None
    payload: dict[str, Any] = field(default_factory=dict)
    trace: tuple = ()
    event_id: str = ""


@dataclass(frozen=True)
class ValidationContext:
    """What a template may look at when validating its parameters (no timeline yet)."""

    profile: Any
    start_month: str
    horizon_months: int
    where: str


class EventTemplate(Protocol):
    """Every template: validation of its parameters and compilation to modifiers (no randomness)."""

    id: str

    def validate(self, params: dict, ctx: Any) -> dict: ...

    def compile(self, event: EventSpec, ctx: Any) -> list[Modifier]: ...


# --------------------------------------------------------------------------------------------
# parameter validation (contract: contracts/event-catalog.json)
# --------------------------------------------------------------------------------------------

@functools.lru_cache(maxsize=1)
def _catalog_for(path: str) -> dict[str, dict]:
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    return {t["id"]: t for t in doc["templates"]}


def event_catalog() -> dict[str, dict]:
    """Templates of ``contracts/event-catalog.json`` by id."""
    return _catalog_for(str(catalog.repo_root() / "contracts" / "event-catalog.json"))


def _options(param: dict, profile_categories: list[str]) -> list[str] | None:
    values: list[str] | None = None
    if "options" in param:
        values = [str(o["value"]) for o in param["options"]]
    elif "options_source" in param:
        kind = param["options_source"].removeprefix("catalog:")
        if kind == "profile_categories":
            values = list(profile_categories)
        elif kind in KIND_TABLE:
            values = [str(v) for v in catalog.catalogue_ids(KIND_TABLE[kind])]
    if values is not None:
        values = values + [str(o["value"]) for o in param.get("extra_options", [])]
    return values


def _check_value(where: str, param: dict, value: Any, options: list[str] | None) -> Any:
    ptype, pid = param["type"], param["id"]
    err: Callable[[str], RequestError] = lambda msg: RequestError(f"{where}: parameter '{pid}' {msg}",
                                                                 "INVALID_PARAMS")
    if ptype in ("string", "choice") and not isinstance(value, str):
        if ptype == "choice" and isinstance(value, (int, float)) and not isinstance(value, bool):
            value = str(value)  # option values like "2" may arrive as numbers
        else:
            raise err("must be text")
    if ptype == "choice" and options is not None and value not in options:
        raise err(f"must be one of {options if len(options) <= 12 else options[:12] + ['…']}, got {value!r}")
    if ptype == "boolean" and not isinstance(value, bool):
        raise err("must be true or false")
    if ptype == "integer" and (isinstance(value, bool) or not isinstance(value, int)):
        raise err("must be a whole number")
    if ptype in ("number", "currency") and (isinstance(value, bool) or not isinstance(value, (int, float))
                                            or not math.isfinite(value)):
        raise err("must be a number")
    if ptype in ("integer", "number", "currency"):
        if "min" in param and value < param["min"]:
            raise err(f"must be at least {param['min']}, got {value}")
        if "max" in param and value > param["max"]:
            raise err(f"must be at most {param['max']}, got {value}")
    return value


def validate_params(template_id: str, params: dict, where: str, profile_categories: list[str]) -> dict:
    """Validate ``params`` against the catalogue (type, range, options, required, unknown keys) and add the
    catalogue defaults. ``where`` names the node/event for the error message. Returns a new dict."""
    templates = event_catalog()
    if template_id not in templates:
        raise RequestError(f"{where}: unknown template '{template_id}'; known: {sorted(templates)}",
                           "UNKNOWN_TEMPLATE")
    specs = {p["id"]: p for p in templates[template_id]["params"]}
    unknown = sorted(set(params) - set(specs))
    if unknown:
        raise RequestError(f"{where}: unknown parameter(s) {unknown} for template '{template_id}'; "
                           f"allowed: {sorted(specs)}", "INVALID_PARAMS")
    out: dict[str, Any] = {}
    for pid, spec in specs.items():
        if pid in params and params[pid] is not None:
            out[pid] = _check_value(where, spec, params[pid], _options(spec, profile_categories))
        elif spec.get("required"):
            raise RequestError(f"{where}: required parameter '{pid}' is missing", "INVALID_PARAMS")
        elif "default" in spec:
            out[pid] = spec["default"]
    return out
