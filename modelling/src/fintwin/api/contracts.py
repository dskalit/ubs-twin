"""Validation of ``contracts/`` (plan 05 §1, §5).

* every schema is a valid JSON Schema (draft 2020-12);
* every ``examples/<name>.example.json`` validates against ``<name>.schema.json``;
* every ``maps_to`` of ``questionnaire.json`` is a path that exists in ``profile.schema.json``;
* every catalogue / enum value used in examples exists: event templates and their parameters,
  option values (inline or from ``reference-data`` catalogue tables), question ids.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from fintwin.reference import catalog

#: ``options_source: "catalog:<kind>"`` kinds served by ``GET /catalog/options/{kind}`` (plan 05 §2)
OPTION_KINDS = ("cantons", "cities", "fields_of_study", "occupations", "institutions", "countries",
                "profile_categories")
#: kind -> catalogue table (kinds without a table, i.e. profile_categories, are not checked here)
KIND_TABLE = {"cantons": "cantons", "cities": "geo", "fields_of_study": "fields_of_study",
              "occupations": "occupations", "institutions": "institutions", "countries": "countries"}


def default_contracts_dir() -> Path:
    return catalog.repo_root() / "contracts"


def _load(path: Path) -> Any:
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def schema_property(schema: dict, path: str) -> bool:
    """True if the dotted ``path`` (e.g. ``context.household.adults``) exists in ``schema``."""
    defs = schema.get("$defs", {})

    def resolve(node: dict) -> dict:
        while "$ref" in node:
            node = defs[node["$ref"].rsplit("/", 1)[-1]]
        return node

    node = resolve(schema)
    for part in path.split("."):
        props = node.get("properties", {})
        if part not in props:
            return False
        node = resolve(props[part])
    return True


def validate_contracts(contracts_dir: Path | None = None, reference_dir: Path | None = None) -> list[str]:
    """All problems found in ``contracts/`` (empty list = all good)."""
    root = contracts_dir or default_contracts_dir()
    ref_root = reference_dir or root.parent / "reference-data"
    errors: list[str] = []
    schemas = _check_schemas(root, errors)
    _check_examples(root, schemas, errors)
    questionnaire = _load(root / "questionnaire.json")
    events = _load(root / "event-catalog.json")
    _check_versions(root, errors)
    _check_maps_to(questionnaire, schemas.get("profile"), errors)
    with catalog.use_reference_dir(ref_root):
        _check_option_sources(questionnaire, events, errors)
        _check_example_enums(root, questionnaire, events, errors)
    return errors


def _check_schemas(root: Path, errors: list[str]) -> dict[str, dict]:
    schemas: dict[str, dict] = {}
    for path in sorted(root.glob("*.schema.json")):
        name = path.name.removesuffix(".schema.json")
        schema = _load(path)
        try:
            Draft202012Validator.check_schema(schema)
        except Exception as exc:
            errors.append(f"{path.name}: not a valid draft 2020-12 schema ({exc})")
            continue
        schemas[name] = schema
    return schemas


def _check_examples(root: Path, schemas: dict[str, dict], errors: list[str]) -> None:
    examples = sorted((root / "examples").glob("*.example.json"))
    seen = set()
    for path in examples:
        name = path.name.removesuffix(".example.json")
        seen.add(name)
        if name not in schemas:
            errors.append(f"examples/{path.name}: no schema {name}.schema.json")
            continue
        validator = Draft202012Validator(schemas[name])
        for err in sorted(validator.iter_errors(_load(path)), key=lambda e: list(e.absolute_path)):
            where = "/".join(str(p) for p in err.absolute_path) or "(root)"
            errors.append(f"examples/{path.name}: {where}: {err.message[:200]}")
    for name in sorted(set(schemas) - seen):
        errors.append(f"{name}.schema.json: no example examples/{name}.example.json")


# The scenario result is versioned on its own (1.1.0 and 1.2.0: additive fields, plan 05 section 1.1); its example is
# checked against the schema's ``const`` by the example validation, everything else shares one version.
SEPARATELY_VERSIONED = ("scenario-result.schema.json", "scenario-result.example.json")


def _check_versions(root: Path, errors: list[str]) -> None:
    versions = {}
    for path in [*root.glob("*.json"), *(root / "examples").glob("*.json")]:
        if path.name in SEPARATELY_VERSIONED:
            continue
        data = _load(path)
        if isinstance(data, dict) and "schema_version" in data:
            versions[path.name] = data["schema_version"]
    # minor and patch versions are per document (plan 05 §1.1: a new template is a minor change of the catalogue)
    if len({str(v).split(".")[0] for v in versions.values()}) > 1:
        errors.append(f"schema_version differs between files (major version): {versions}")


def _questions(questionnaire: dict):
    for section in questionnaire["sections"]:
        yield from section["questions"]


def _check_maps_to(questionnaire: dict, profile_schema: dict | None, errors: list[str]) -> None:
    if profile_schema is None:
        errors.append("profile.schema.json is missing: cannot check maps_to")
        return
    for q in _questions(questionnaire):
        target = q.get("maps_to")
        if target is not None and not schema_property(profile_schema, target):
            errors.append(f"questionnaire.json: {q['id']}: maps_to {target!r} does not exist in profile.schema.json")


def _kinds(node: Any) -> list[str]:
    """``options_source`` values (kind part) found anywhere inside ``node``."""
    found: list[str] = []
    if isinstance(node, dict):
        src = node.get("options_source")
        if isinstance(src, str):
            found.append(src)
        for v in node.values():
            found += _kinds(v)
    elif isinstance(node, list):
        for v in node:
            found += _kinds(v)
    return found


def _check_option_sources(questionnaire: dict, events: dict, errors: list[str]) -> None:
    for where, doc in (("questionnaire.json", questionnaire), ("event-catalog.json", events)):
        for src in _kinds(doc):
            kind = src.removeprefix("catalog:")
            if not src.startswith("catalog:") or kind not in OPTION_KINDS:
                errors.append(f"{where}: options_source {src!r} is not one of catalog:{{{', '.join(OPTION_KINDS)}}}")


def _allowed_values(spec: dict) -> set[str] | None:
    """Allowed values of a choice question/param; None if it cannot be enumerated."""
    allowed: set[str] = set()
    if "options" in spec:
        allowed |= {str(o["value"]) for o in spec["options"]}
    src = spec.get("options_source")
    if src:
        table = KIND_TABLE.get(src.removeprefix("catalog:"))
        if table is None:
            return None
        allowed |= set(catalog.catalogue_ids(table))
    allowed |= {str(o["value"]) for o in spec.get("extra_options", [])}
    return allowed or None


def _check_value(where: str, spec: dict, value: Any, errors: list[str]) -> None:
    if spec.get("type") in ("single_choice", "choice") and value is not None:
        allowed = _allowed_values(spec)
        if allowed is not None and str(value) not in allowed:
            errors.append(f"{where}: value {value!r} is not an allowed option")
    if spec.get("type") == "list" and isinstance(value, list):
        fields = {f["id"]: f for f in spec.get("item_fields", [])}
        for i, item in enumerate(value):
            for key, v in item.items():
                if key not in fields:
                    errors.append(f"{where}[{i}]: unknown item field {key!r}")
                else:
                    _check_value(f"{where}[{i}].{key}", fields[key], v, errors)


def _check_example_enums(root: Path, questionnaire: dict, events: dict, errors: list[str]) -> None:
    questions = {q["id"]: q for q in _questions(questionnaire)}
    answers_path = root / "examples" / "questionnaire-answers.example.json"
    if answers_path.exists():
        for key, value in _load(answers_path)["answers"].items():
            if key not in questions:
                errors.append(f"questionnaire-answers.example.json: unknown question id {key!r}")
            else:
                _check_value(f"questionnaire-answers.example.json: {key}", questions[key], value, errors)
    request_path = root / "examples" / "scenario-request.example.json"
    if request_path.exists():
        templates = {t["id"]: t for t in events["templates"]}
        _check_tree(_load(request_path)["tree"], templates, errors)
    profile_path = root / "examples" / "profile.example.json"
    if profile_path.exists():
        ctx = _load(profile_path)["context"]
        for key, kind in (("canton", "cantons"), ("city_id", "cities"), ("field_id", "fields_of_study")):
            value = ctx.get(key) if key != "field_id" else ctx["education"].get("field_id")
            if value is not None and value not in catalog.catalogue_ids(KIND_TABLE[kind]):
                errors.append(f"profile.example.json: context {key} {value!r} is not in the {kind} catalogue")
        occ = ctx["employment"].get("occupation_id")
        if occ is not None and occ not in catalog.catalogue_ids("occupations"):
            errors.append(f"profile.example.json: occupation_id {occ!r} is not in the occupations catalogue")


def _check_tree(node: dict, templates: dict[str, dict], errors: list[str]) -> None:
    for event in node.get("events", []):
        where = f"scenario-request.example.json: event {event['id']}"
        tpl = templates.get(event["template"])
        if tpl is None:
            errors.append(f"{where}: unknown template {event['template']!r}")
            continue
        params = {p["id"]: p for p in tpl["params"]}
        for key, value in event.get("params", {}).items():
            if key not in params:
                errors.append(f"{where}: unknown parameter {key!r} for template {tpl['id']}")
            else:
                _check_value(f"{where}: {key}", params[key], value, errors)
        for pid, p in params.items():
            if p.get("required") and pid not in event.get("params", {}):
                errors.append(f"{where}: required parameter {pid!r} of {tpl['id']} is missing")
    for child in node.get("children", []):
        _check_tree(child, templates, errors)
