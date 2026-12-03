"""The API's logic without HTTP (shared by the FastAPI app and the CLI): catalogues, profile building and
the cached scenario run (plan 05 §2)."""

from __future__ import annotations

import contextlib
import dataclasses
import functools
import hashlib
import io
import json
import logging
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pandas as pd
from jsonschema import Draft202012Validator

import fintwin
from fintwin.api import hashing
from fintwin.api.errors import ApiError, not_found
from fintwin.api.settings import Settings, load_settings
from fintwin.api.store import ProfileStore, ResultCache
from fintwin.engine.request import parse_request
from fintwin.profile import ProfileInputError, ProfileInputs, build_profile
from fintwin.profile.ingest import list_profile_ids, load_dataset
from fintwin.profile.models import Profile
from fintwin.reference import catalog
from fintwin.reference.citation import citation as make_citation

log = logging.getLogger("fintwin.api")

ScenarioRunner = Callable[[Profile, dict[str, Any]], dict[str, Any]]


def _lazy_scenario_result(profile: Profile, request: dict[str, Any]) -> dict[str, Any]:
    """Calls ``fintwin.analysis.assemble.scenario_result``, imported only now (plan 04 is built in parallel
    with the API, and invalid requests must be answered even when it is missing)."""
    try:
        from fintwin.analysis.assemble import scenario_result
    except ImportError as exc:  # pragma: no cover - depends on the branch
        raise ApiError("INTERNAL_ERROR", "the scenario engine is not available in this installation",
                       {"reason": str(exc)}) from exc
    return scenario_result(profile, request)


def get_scenario_runner() -> ScenarioRunner:
    """FastAPI dependency: the function that computes a ScenarioResult (override it in tests)."""
    return _lazy_scenario_result


@functools.lru_cache(maxsize=1)
def _result_validator(path: str) -> Draft202012Validator:
    return Draft202012Validator(json.loads(Path(path).read_text(encoding="utf-8")))


def _contracts() -> Path:
    return catalog.repo_root() / "contracts"


def _read_contract(name: str) -> dict[str, Any]:
    return json.loads((_contracts() / name).read_text(encoding="utf-8"))


def parse_json_bytes(data: bytes, what: str) -> Any:
    """JSON from request bytes; ``BAD_JSON`` (HTTP 400) when malformed."""
    try:
        return json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ApiError("BAD_JSON", f"{what} is not valid JSON: {exc}") from exc
    except RecursionError as exc:
        raise ApiError("BAD_JSON", f"{what} is nested too deeply") from exc


def _compact(**fields: Any) -> dict[str, Any]:
    return {k: v for k, v in fields.items() if v not in (None, {}, "")}


class Service:
    """Catalogues, profiles and scenario runs on top of the file caches."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or load_settings()
        self.profiles = ProfileStore(self.settings.cache_dir)
        self.results = ResultCache(self.settings.cache_dir)
        self._locks: dict[str, tuple[threading.Lock, int]] = {}
        self._locks_guard = threading.Lock()

    # ---- static documents ------------------------------------------------------------------

    def health(self) -> dict[str, str]:
        return {"status": "ok", "engine_version": fintwin.__version__,
                "contracts_version": _read_contract("questionnaire.json")["schema_version"],
                "reference_data_hash": hashing.reference_data_hash()}

    def questionnaire(self) -> dict[str, Any]:
        return _read_contract("questionnaire.json")

    def event_catalog(self) -> dict[str, Any]:
        """``event-catalog.json`` without the templates of a phase that is not enabled yet."""
        doc = _read_contract("event-catalog.json")
        doc["templates"] = [t for t in doc["templates"] if t.get("phase", 1) <= self.settings.enabled_phase]
        return doc

    def source(self, source_id: str) -> dict[str, Any]:
        try:
            row = catalog.load_sources()[source_id]
        except KeyError:
            raise not_found(f"source {source_id!r} not found", source_id=source_id) from None
        return {**dataclasses.asdict(row), "citation": make_citation(source_id)}

    # ---- option lists ----------------------------------------------------------------------

    def options(self, kind: str, profile_id: str | None) -> list[dict[str, Any]]:
        """``[{value, label, group?, extra?}]`` of ``GET /catalog/options/{kind}`` (file order)."""
        if kind == "profile_categories":
            if not profile_id:
                raise ApiError("INVALID_REQUEST", "the query parameter profile_id is required for "
                               "profile_categories", {"param": "profile_id"})
            profile = Profile.model_validate(self.profiles.load(profile_id))
            return [_compact(value=c.category, label=c.label, group=c.class_) for c in profile.categories]
        build = _OPTION_BUILDERS.get(kind)
        if build is None:
            raise not_found(f"option kind {kind!r} not found", kind=kind, known=sorted([*_OPTION_BUILDERS, "profile_categories"]))
        table = catalog.load_catalogue_table(_OPTION_TABLE[kind])
        return [build(r) for r in table.to_dict("records")]

    # ---- profiles --------------------------------------------------------------------------

    def dataset_profiles(self) -> list[dict[str, Any]]:
        records = load_dataset().records
        return [{"profile_id": pid, "display_name": r.profile.get("display_name") or None,
                 "age": int(float(r.profile["age_at_start"])), "employment_status": r.profile["employment_status"],
                 "city": r.profile["city"]} for pid, r in sorted(records.items())]

    def _store(self, profile: Profile) -> dict[str, Any]:
        document = profile.to_json_dict()
        self.profiles.save(profile.profile_id, document)
        return document

    def build_dataset(self, profile_id: str, answers: Any | None) -> dict[str, Any]:
        if profile_id not in list_profile_ids():
            raise not_found(f"synthetic profile {profile_id!r} not found", profile_id=profile_id)
        if answers is not None and not isinstance(answers, dict):
            raise ApiError("INVALID_REQUEST", "the body must be a QuestionnaireAnswers object")
        inputs = ProfileInputs.from_dataset(profile_id, answers or None)
        return self._store(build_profile(inputs))

    def build_upload(self, transactions: bytes, filename: str | None, answers: Any,
                     as_of_date: str | None = None) -> dict[str, Any]:
        """Profile of an uploaded ledger. ``profile_id = "U-" + first 8 hex of SHA-256(transactions bytes +
        answers JSON)`` (plan 05 §2); a given ``as_of_date`` is part of the hashed text."""
        if not isinstance(answers, dict):
            raise ApiError("INVALID_REQUEST", "'answers' must be a QuestionnaireAnswers JSON object")
        frame = _read_ledger(transactions, filename)
        inputs = ProfileInputs.from_upload(frame, answers, as_of_date=as_of_date)
        text = hashing.canonical_json(answers) + (as_of_date or "")
        digest = hashlib.sha256(transactions + text.encode("utf-8")).hexdigest()
        inputs.profile_id = "U-" + digest[:8]
        return self._store(build_profile(inputs))

    def profile(self, profile_id: str) -> dict[str, Any]:
        return self.profiles.load(profile_id)

    # ---- scenarios -------------------------------------------------------------------------

    def run_scenario(self, doc: Any, runner: ScenarioRunner) -> tuple[bytes, str, bool]:
        """Validated, cached scenario run: ``(result JSON bytes, cache key, was_cached)``.

        The request is validated first (same errors as the engine would raise), so invalid requests are
        never cached and never reach the Monte Carlo. A hit returns the stored bytes unchanged.
        """
        if not isinstance(doc, dict) or not isinstance(doc.get("profile_id"), str):
            raise ApiError("INVALID_REQUEST", "the body must be a ScenarioRequest object with a profile_id")
        profile_doc = self.profiles.load(doc["profile_id"])
        profile = Profile.model_validate(profile_doc)
        try:
            parsed = parse_request(doc, profile)
        except RecursionError as exc:
            raise ApiError("INVALID_REQUEST", "the request is nested too deeply") from exc
        key = hashing.cache_key(dataclasses.asdict(parsed), hashing.profile_hash(profile_doc))
        cached = self.results.get(key)
        if cached is not None:
            return cached, key, True
        with self._key_lock(key):  # identical concurrent requests compute once; the others wait and hit
            cached = self.results.get(key)
            if cached is not None:
                return cached, key, True
            data = self._compute(profile, doc, runner)
            self.results.put(key, data)
        return data, key, False

    @contextlib.contextmanager
    def _key_lock(self, key: str) -> Iterator[None]:
        """A lock per cache key, forgotten when nobody waits for it any more."""
        with self._locks_guard:
            lock, users = self._locks.get(key, (threading.Lock(), 0))
            self._locks[key] = (lock, users + 1)
        try:
            with lock:
                yield
        finally:
            with self._locks_guard:
                lock, users = self._locks[key]
                if users == 1:
                    del self._locks[key]
                else:
                    self._locks[key] = (lock, users - 1)

    def _compute(self, profile: Profile, doc: dict[str, Any], runner: ScenarioRunner) -> bytes:
        """Run the engine and serialise (and, if configured, contract-check) the result."""
        result = runner(profile, doc)
        if self.settings.validate_results:
            problems = [f"{'/'.join(map(str, e.absolute_path))}: {e.message[:120]}"
                        for e in _result_validator(str(_contracts() / "scenario-result.schema.json"))
                        .iter_errors(result)]
            if problems:
                log.error("scenario result violates the contract: %s", problems[:5])
                raise ApiError("INTERNAL_ERROR", "the scenario result violated the result contract",
                               {"violations": problems[:5]})
        return json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _read_ledger(data: bytes, filename: str | None) -> pd.DataFrame:
    """Uploaded transactions (CSV or JSON rows) as a frame of strings."""
    is_json = (filename or "").lower().endswith(".json") or data.lstrip()[:1] in (b"[", b"{")
    try:
        if is_json:
            rows = json.loads(data.decode("utf-8"))
            if isinstance(rows, dict):
                rows = rows.get("transactions", rows)
            if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
                raise ValueError("expected a list of transaction objects")
            return pd.DataFrame(rows)
        return pd.read_csv(io.BytesIO(data), dtype=str, keep_default_na=False)
    except RecursionError as exc:
        raise ApiError("BAD_JSON", "the transactions file is nested too deeply") from exc
    except (ValueError, UnicodeDecodeError, pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        raise ProfileInputError(f"could not read the transactions file as {'JSON' if is_json else 'CSV'}: "
                                f"{exc}") from exc


def _canton_options(r: dict[str, str]) -> dict[str, Any]:
    return _compact(value=r["canton"], label=r["name_en"], extra=_compact(great_region=r["great_region"]))


def _city_options(r: dict[str, str]) -> dict[str, Any]:
    return _compact(value=r["city_id"], label=r["name"], group=r["canton"], extra=_compact(canton=r["canton"]))


_OPTION_TABLE = {"cantons": "cantons", "cities": "geo", "fields_of_study": "fields_of_study",
                 "occupations": "occupations", "institutions": "institutions", "countries": "countries"}
_OPTION_BUILDERS: dict[str, Callable[[dict[str, str]], dict[str, Any]]] = {
    "cantons": _canton_options,
    "cities": _city_options,
    "fields_of_study": lambda r: _compact(value=r["field_id"], label=r["label_en"],
                                          extra=_compact(fso_field_code=r["fso_field_code"])),
    "occupations": lambda r: _compact(value=r["occupation_id"], label=r["label_en"],
                                      extra=_compact(typical_education=r["typical_education"])),
    "institutions": lambda r: _compact(value=r["institution_id"], label=r["name"], group=r["type"],
                                       extra=_compact(city_id=r["city_id"])),
    "countries": lambda r: _compact(value=r["country"], label=r["name_en"], extra=_compact(currency=r["currency"])),
}
