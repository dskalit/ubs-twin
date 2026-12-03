"""Every endpoint of the API (plan 05 §2, §5): success bodies validate against their schema, every error
code, the result cache and its key. The scenario computation is replaced by a fake that returns
``contracts/examples/scenario-result.example.json`` (plan 04 is built in parallel); one ``integration`` test
uses the real function."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

import fintwin
from fintwin.api import hashing
from fintwin.api.app import create_app
from fintwin.api.errors import ApiError
from fintwin.api.service import get_scenario_runner

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts"


def _json(name: str) -> dict:
    return json.loads((CONTRACTS / name).read_text(encoding="utf-8"))


def _validator(schema: str) -> Draft202012Validator:
    return Draft202012Validator(_json(schema))


def assert_valid(schema: str, document) -> None:
    errors = [e.message[:150] for e in _validator(schema).iter_errors(document)]
    assert not errors, errors[:3]


def assert_error(response, status: int, code: str) -> dict:
    """Error body valid against ``error.schema.json`` with the expected status and code."""
    assert response.status_code == status, response.content[:300]
    body = response.json()
    assert_valid("error.schema.json", body)
    assert body["error"]["code"] == code, body
    assert "Traceback" not in body["error"]["message"]
    return body["error"]


class FakeRunner:
    """Stands in for ``fintwin.analysis.assemble.scenario_result``; counts the calls."""

    def __init__(self) -> None:
        self.calls = 0
        self.fail: Exception | None = None
        self.break_result = False

    def __call__(self, profile, request):
        self.calls += 1
        if self.fail:
            raise self.fail
        result = _json("examples/scenario-result.example.json")
        result["profile_id"] = profile.profile_id
        if self.break_result:
            del result["disclaimer"]
        return result


@pytest.fixture(scope="module")
def runner() -> FakeRunner:
    return FakeRunner()


@pytest.fixture(scope="module")
def client(tmp_path_factory, runner) -> TestClient:
    app = create_app(tmp_path_factory.mktemp("cache"))
    app.dependency_overrides[get_scenario_runner] = lambda: runner
    return TestClient(app)


@pytest.fixture(scope="module")
def alexia(client) -> dict:
    """P00001 built through the API (a few seconds)."""
    response = client.post("/profiles/dataset/P00001")
    assert response.status_code == 200
    return response.json()


@pytest.fixture
def request_doc() -> dict:
    return _json("examples/scenario-request.example.json")


def post_json(client: TestClient, path: str, doc) -> object:
    return client.post(path, content=json.dumps(doc).encode(), headers={"content-type": "application/json"})


# ---- documents ----------------------------------------------------------------------------------

def _reference_hash_by_hand(root: Path) -> str:
    """SHA-256 over path + bytes of tables/*.csv|json (sorted) and sources.csv, computed independently."""
    import hashlib
    digest = hashlib.sha256()
    files = sorted(f for f in (root / "tables").iterdir() if f.suffix in (".csv", ".json")) + [root / "sources.csv"]
    for f in files:
        digest.update(f.relative_to(root).as_posix().encode() + b"\0" + f.read_bytes() + b"\0")
    return digest.hexdigest()


def test_health(client):
    body = client.get("/health").json()
    assert set(body) == {"status", "engine_version", "contracts_version", "reference_data_hash"}
    assert body["status"] == "ok" and body["contracts_version"] == "1.0.0"
    assert body["engine_version"] == fintwin.__version__
    assert body["reference_data_hash"] == _reference_hash_by_hand(CONTRACTS.parent / "reference-data")


def test_health_hash_follows_the_reference_folder(client, reference_copy):
    from fintwin.reference import catalog
    before = client.get("/health").json()["reference_data_hash"]
    assert before == _reference_hash_by_hand(reference_copy)
    _touch(reference_copy / "tables" / "geo.csv", "\n")
    catalog.clear_caches()
    after = client.get("/health").json()["reference_data_hash"]
    assert after != before and after == _reference_hash_by_hand(reference_copy)


def test_questionnaire_is_the_contract_file(client):
    assert client.get("/questionnaire").json() == _json("questionnaire.json")


def test_event_catalog_hides_templates_of_disabled_phases(client):
    templates = client.get("/catalog/events").json()["templates"]
    ids = [t["id"] for t in templates]
    assert ids == ["start_studies", "start_job", "move", "one_off", "recurring_change", "change_workload",
                   "career_break", "invest_monthly", "buy_home"]
    assert all(t["phase"] <= 2 for t in templates)


@pytest.mark.parametrize("kind, value", [
    ("cantons", "ZH"), ("cities", "zurich"), ("fields_of_study", "business_economics"),
    ("occupations", "software_developer"), ("institutions", "eth_zurich")])
def test_catalog_options(client, kind, value):
    options = client.get(f"/catalog/options/{kind}").json()
    assert {o["value"] for o in options} >= {value}
    assert all(set(o) <= {"value", "label", "group", "extra"} and o["label"] for o in options)


def test_city_options_carry_their_canton_for_the_dependent_dropdown(client):
    city = next(o for o in client.get("/catalog/options/cities").json() if o["value"] == "lausanne")
    assert city["extra"]["canton"] == "VD" and city["group"] == "VD"


def test_countries_options_come_from_the_countries_table(client, reference_copy):
    from fintwin.reference import catalog
    assert client.get("/catalog/options/countries").json() == []  # the fixture folder has no countries table
    (reference_copy / "tables" / "countries.csv").write_text(
        "country,name_en,currency,source_id,notes\nCH,Switzerland,CHF,placeholder,\nDE,Germany,EUR,placeholder,\n",
        encoding="utf-8")
    catalog.clear_caches()
    assert client.get("/catalog/options/countries").json() == [
        {"value": "CH", "label": "Switzerland", "extra": {"currency": "CHF"}},
        {"value": "DE", "label": "Germany", "extra": {"currency": "EUR"}}]


def test_profile_categories_options_need_a_built_profile(client, alexia):
    options = client.get("/catalog/options/profile_categories", params={"profile_id": "P00001"}).json()
    assert {o["value"] for o in options} == {c["category"] for c in alexia["categories"]}
    assert_error(client.get("/catalog/options/profile_categories"), 422, "INVALID_REQUEST")
    assert_error(client.get("/catalog/options/profile_categories", params={"profile_id": "P99999"}), 404,
                 "NOT_FOUND")


def test_unknown_option_kind_is_404(client):
    assert_error(client.get("/catalog/options/planets"), 404, "NOT_FOUND")


def test_source(client):
    body = client.get("/sources/placeholder").json()
    assert body["source_id"] == "placeholder" and body["citation"].startswith("Project team")
    assert_error(client.get("/sources/nope"), 404, "NOT_FOUND")


# ---- profiles -----------------------------------------------------------------------------------

def test_dataset_list(client):
    rows = client.get("/profiles/dataset").json()
    assert len(rows) == 1200
    first = rows[0]
    assert set(first) == {"profile_id", "display_name", "age", "employment_status", "city"}
    assert first == {"profile_id": "P00001", "display_name": "Alexia", "age": 20,
                     "employment_status": "student", "city": "Lausanne"}


def test_dataset_profile_validates_and_is_served_back(client, alexia):
    assert_valid("profile.schema.json", alexia)
    assert alexia["profile_id"] == "P00001" and alexia["source"] == "dataset"
    assert client.get("/profiles/P00001").json() == alexia


def test_dataset_profile_with_answers_keeps_its_id(client, alexia):
    answers = {"schema_version": "1.0.0", "answers": {"about.household_adults": 2}}
    try:
        rebuilt = post_json(client, "/profiles/dataset/P00001", answers).json()
        assert_valid("profile.schema.json", rebuilt)
        assert rebuilt["profile_id"] == "P00001" and rebuilt != alexia
    finally:
        client.post("/profiles/dataset/P00001")


def test_unknown_dataset_profile_is_404(client):
    assert_error(client.post("/profiles/dataset/P99999"), 404, "NOT_FOUND")


def test_dataset_profile_with_bad_json_or_answers(client):
    bad = client.post("/profiles/dataset/P00001", content=b"{nope")
    assert_error(bad, 400, "BAD_JSON")
    unknown = post_json(client, "/profiles/dataset/P00001", {"schema_version": "1.0.0",
                                                              "answers": {"about.nonsense": 1}})
    assert_error(unknown, 422, "PROFILE_INPUT_ERROR")
    assert_error(post_json(client, "/profiles/dataset/P00001", [1, 2]), 422, "INVALID_REQUEST")


def test_unknown_profile_is_404(client):
    assert_error(client.get("/profiles/U-00000000"), 404, "NOT_FOUND")
    assert_error(client.get("/profiles/..%2Fetc"), 404, "NOT_FOUND")


def _upload(client: TestClient, ledger: bytes, answers: dict | bytes, filename: str = "tx.csv", **extra):
    answers_bytes = answers if isinstance(answers, bytes) else json.dumps(answers).encode()
    files = {"transactions": (filename, ledger), "answers": ("answers.json", answers_bytes)}
    return client.post("/profiles/upload", files=files, data=extra)


def test_upload_csv_profile_id_is_a_content_hash(client, ledger_small, answers_small):
    ledger = ledger_small.read_bytes()
    response = _upload(client, ledger, answers_small)
    assert response.status_code == 200, response.content[:300]
    profile = response.json()
    assert_valid("profile.schema.json", profile)
    expected = hashlib.sha256(ledger + hashing.canonical_json(answers_small).encode()).hexdigest()[:8]
    assert profile["profile_id"] == "U-" + expected and profile["source"] == "upload"
    assert client.get(f"/profiles/{profile['profile_id']}").json() == profile
    assert _upload(client, ledger, answers_small).json() == profile  # same input, same profile
    other = _upload(client, ledger + b"\n", answers_small).json()
    assert other["profile_id"] != profile["profile_id"]


def test_upload_json_rows(client, ledger_small, answers_small):
    import csv
    rows = list(csv.DictReader(ledger_small.read_text(encoding="utf-8").splitlines()))
    response = _upload(client, json.dumps(rows).encode(), answers_small, filename="tx.json")
    assert response.status_code == 200, response.content[:300]
    assert_valid("profile.schema.json", response.json())


def test_upload_accepts_answers_as_a_plain_form_field_and_as_of_date(client, ledger_small, answers_small):
    response = client.post("/profiles/upload", files={"transactions": ("tx.csv", ledger_small.read_bytes())},
                           data={"answers": json.dumps(answers_small), "as_of_date": "2025-08-31"})
    assert response.status_code == 200, response.content[:300]
    assert_valid("profile.schema.json", response.json())
    text = hashing.canonical_json(answers_small) + "2025-08-31"
    expected = hashlib.sha256(ledger_small.read_bytes() + text.encode()).hexdigest()[:8]
    assert response.json()["profile_id"] == "U-" + expected  # plan 05: bytes + canonical answers + as_of_date


def test_upload_errors(client, ledger_small, answers_small):
    ledger = ledger_small.read_bytes()
    assert_error(_upload(client, ledger, b"{not json"), 400, "BAD_JSON")
    assert_error(_upload(client, ledger, {"about.age": 30}), 422, "PROFILE_INPUT_ERROR")  # no cash_today
    no_category = b"date,amount_chf\n2025-01-01,10\n"
    assert_error(_upload(client, no_category, answers_small), 422, "PROFILE_INPUT_ERROR")
    assert_error(_upload(client, b"[1, 2]", answers_small, filename="x.json"), 422, "PROFILE_INPUT_ERROR")
    eur = ledger.replace(b",CHF,", b",EUR,")
    assert_error(_upload(client, eur, answers_small), 422, "PROFILE_INPUT_ERROR")
    assert_error(client.post("/profiles/upload", files={"answers": ("a.json", b"{}")}), 422, "INVALID_REQUEST")
    assert_error(client.post("/profiles/upload", content=b"x"), 422, "INVALID_REQUEST")


# ---- scenarios ----------------------------------------------------------------------------------

def test_run_returns_a_valid_result_and_caches_it(client, runner, alexia, request_doc):
    calls = runner.calls
    first = post_json(client, "/scenarios/run", request_doc)
    assert first.status_code == 200, first.content[:300]
    assert_valid("scenario-result.schema.json", first.json())
    assert first.headers["x-cache"] == "miss"
    second = post_json(client, "/scenarios/run", request_doc)
    assert second.headers["x-cache"] == "hit"
    assert second.content == first.content and second.headers["x-cache-key"] == first.headers["x-cache-key"]
    assert runner.calls == calls + 1
    # key order and whitespace of the request do not matter
    reordered = json.dumps(dict(reversed(list(request_doc.items()))), indent=3).encode()
    third = client.post("/scenarios/run", content=reordered)
    assert third.headers["x-cache"] == "hit" and third.content == first.content


def test_a_different_request_is_a_different_key(client, runner, alexia, request_doc):
    first = post_json(client, "/scenarios/run", request_doc)
    changed = copy.deepcopy(request_doc)
    changed["seed"] = request_doc["seed"] + 1
    second = post_json(client, "/scenarios/run", changed)
    assert second.headers["x-cache-key"] != first.headers["x-cache-key"] and second.headers["x-cache"] == "miss"


def test_rebuilt_profile_changes_the_cache_key(client, runner, alexia, request_doc):
    first = post_json(client, "/scenarios/run", request_doc)
    answers = {"schema_version": "1.0.0", "answers": {"about.household_adults": 2}}
    try:
        post_json(client, "/profiles/dataset/P00001", answers)
        calls = runner.calls
        second = post_json(client, "/scenarios/run", request_doc)
        assert second.headers["x-cache"] == "miss" and runner.calls == calls + 1
        assert second.headers["x-cache-key"] != first.headers["x-cache-key"]
    finally:
        client.post("/profiles/dataset/P00001")
    again = post_json(client, "/scenarios/run", request_doc)  # profile restored: the first result is valid again
    assert again.headers["x-cache"] == "hit" and again.headers["x-cache-key"] == first.headers["x-cache-key"]


@pytest.fixture
def data_copy(tmp_path, monkeypatch):
    """Copies of reference-data, modelling/config and the contracts that the cache key hashes, plus a
    function computing a key from them (real files, nothing patched but the folders)."""
    import shutil

    from fintwin.reference import catalog
    repo = tmp_path / "repo"
    shutil.copytree(CONTRACTS, repo / "contracts")
    shutil.copytree(catalog.repo_root() / "reference-data", repo / "reference-data",
                    ignore=shutil.ignore_patterns("raw", "scripts"))
    shutil.copytree(hashing.CONFIG_DIR, repo / "config")
    monkeypatch.setenv(catalog.ENV_REPO_ROOT, str(repo))
    monkeypatch.setattr(hashing, "CONFIG_DIR", repo / "config")
    catalog.clear_caches()
    yield repo
    monkeypatch.undo()
    catalog.clear_caches()


def _key() -> str:
    return hashing.cache_key({"a": 1}, "p")


def _touch(path: Path, text: str = "\n") -> None:
    path.write_text(path.read_text(encoding="utf-8") + text, encoding="utf-8")


def test_cache_key_follows_reference_config_and_contract_files(data_copy):
    from fintwin.reference import catalog
    base = _key()
    assert _key() == base
    for relative in ("reference-data/tables/rents.csv", "reference-data/sources.csv", "config/engine.json",
                     "config/category_map.csv", "contracts/event-catalog.json",
                     "contracts/scenario-request.schema.json"):
        path = data_copy / relative
        original = path.read_text(encoding="utf-8")
        _touch(path)
        assert _key() == base, "the hashes live as long as the loaded data: no re-read before clear_caches"
        catalog.clear_caches()
        assert _key() != base, relative
        path.write_text(original, encoding="utf-8")
        catalog.clear_caches()
        assert _key() == base


def test_cache_key_ignores_api_settings_and_other_files(data_copy):
    from fintwin.reference import catalog
    base = _key()
    _touch(data_copy / "config" / "api.json", " ")
    (data_copy / "reference-data" / "tables" / "notes.txt").write_text("not data")
    (data_copy / "config" / "notes.md").write_text("not data")
    catalog.clear_caches()
    assert _key() == base


def test_cache_key_depends_on_request_profile_and_version(monkeypatch):
    base = hashing.cache_key({"a": 1}, "p")
    assert hashing.cache_key({"a": 2}, "p") != base and hashing.cache_key({"a": 1}, "q") != base
    monkeypatch.setattr(hashing.fintwin, "__version__", "9.9.9")
    assert hashing.cache_key({"a": 1}, "p") != base


def test_equal_requests_share_a_key(client, runner, alexia, request_doc):
    """seed 7 and 7.0, key order and spelled-out defaults are the same request."""
    request_doc["seed"] = 7
    first = post_json(client, "/scenarios/run", request_doc)
    floaty = copy.deepcopy(request_doc)
    floaty["seed"] = 7.0
    floaty["options"]["quantiles"] = [5.0, 25, 50, 75, 95]
    second = client.post("/scenarios/run", content=json.dumps(floaty).encode())
    assert second.headers["x-cache"] == "hit" and second.headers["x-cache-key"] == first.headers["x-cache-key"]


def test_deeply_nested_json_is_bad_json(client, ledger_small):
    deep = b"[" * 200000
    assert_error(client.post("/scenarios/run", content=deep), 400, "BAD_JSON")
    assert_error(client.post("/profiles/dataset/P00001", content=deep), 400, "BAD_JSON")
    assert_error(_upload(client, ledger_small.read_bytes(), deep), 400, "BAD_JSON")
    assert_error(_upload(client, deep, {"about.age": 30}, filename="tx.json"), 400, "BAD_JSON")


def test_run_errors_of_the_request(client, runner, alexia, request_doc):
    calls = runner.calls
    assert_error(client.post("/scenarios/run", content=b"{broken"), 400, "BAD_JSON")
    assert_error(post_json(client, "/scenarios/run", [1]), 422, "INVALID_REQUEST")
    assert_error(post_json(client, "/scenarios/run", {"tree": {}}), 422, "INVALID_REQUEST")
    unknown = copy.deepcopy(request_doc)
    unknown["profile_id"] = "P99999"
    assert_error(post_json(client, "/scenarios/run", unknown), 404, "NOT_FOUND")
    missing = {k: v for k, v in request_doc.items() if k != "tree"}
    assert_error(post_json(client, "/scenarios/run", missing), 422, "INVALID_REQUEST")
    early = copy.deepcopy(request_doc)
    early["start_month"] = "2020-01"
    error = assert_error(post_json(client, "/scenarios/run", early), 422, "INVALID_REQUEST")
    assert error["details"]["reason"] == "START_BEFORE_PROFILE"
    assert runner.calls == calls  # invalid requests never reach the engine


def _event(doc: dict) -> dict:
    return next(e for n in doc["tree"]["children"] for e in n["events"] if e["template"] == "start_studies")


def test_invalid_params_names_node_event_and_param(client, alexia, request_doc):
    _event(request_doc)["params"]["level"] = "doctorate"
    error = assert_error(post_json(client, "/scenarios/run", request_doc), 422, "INVALID_PARAMS")
    assert error["details"] == {"node_id": "masters", "event_id": "msc_unil", "param": "level"}


def test_unknown_template(client, alexia, request_doc):
    _event(request_doc)["template"] = "teleport"
    error = assert_error(post_json(client, "/scenarios/run", request_doc), 422, "UNKNOWN_TEMPLATE")
    assert error["details"]["template"] == "teleport"


def test_too_many_branches(client, alexia, request_doc):
    request_doc["tree"]["children"] = [{"id": f"leaf_{i}", "label": f"Leaf {i}", "events": [], "children": []}
                                       for i in range(17)]
    assert_error(post_json(client, "/scenarios/run", request_doc), 422, "TOO_MANY_BRANCHES")


def test_internal_errors_are_hidden(client, runner, alexia, request_doc, caplog):
    request_doc["seed"] = 4242
    runner.fail = RuntimeError("secret /path/to/file.py line 3")
    try:
        with caplog.at_level("ERROR", logger="fintwin.api"):
            error = assert_error(post_json(client, "/scenarios/run", request_doc), 500, "INTERNAL_ERROR")
    finally:
        runner.fail = None
    assert "secret" not in json.dumps(error) and list(error["details"]) == ["request_id"]
    assert error["details"]["request_id"] in caplog.text and "secret" in caplog.text  # the cause is logged
    runner.break_result = True
    try:
        error = assert_error(post_json(client, "/scenarios/run", request_doc), 500, "INTERNAL_ERROR")
        assert list(error["details"]) == ["request_id"] and "disclaimer" not in json.dumps(error)
    finally:
        runner.break_result = False
    assert post_json(client, "/scenarios/run", request_doc).headers["x-cache"] == "miss"  # nothing was cached


def test_every_500_has_a_request_id_and_no_internals(client, alexia, request_doc, monkeypatch):
    from fintwin.api import service as service_module
    monkeypatch.setattr(service_module, "_lazy_scenario_result", lambda *_: (_ for _ in ()).throw(
        ApiError("INTERNAL_ERROR", "engine missing", {"reason": "No module named secret_module"})))
    request_doc["seed"] = 4245
    fresh = TestClient(create_app(client.app.state.service.settings.cache_dir))
    error = assert_error(post_json(fresh, "/scenarios/run", request_doc), 500, "INTERNAL_ERROR")
    assert list(error["details"]) == ["request_id"] and "secret_module" not in json.dumps(error)


def test_api_error_rejects_unknown_codes():
    with pytest.raises(ValueError):
        ApiError("TEAPOT", "no")


def test_profile_ids_must_match_completely(client, alexia):
    assert_error(client.get("/profiles/P00001%0A"), 404, "NOT_FOUND")


def test_engine_value_errors_become_422(client, runner, alexia, request_doc):
    from fintwin.engine.errors import RequestError
    request_doc["seed"] = 4243
    runner.fail = RequestError("node 'masters', event 'msc_unil': something the schema cannot see",
                               "INVALID_PARAMS")
    try:
        error = assert_error(post_json(client, "/scenarios/run", request_doc), 422, "INVALID_PARAMS")
    finally:
        runner.fail = None
    assert error["details"]["node_id"] == "masters"


def test_engine_codes_outside_the_error_enum_become_invalid_request(client, runner, alexia, request_doc):
    from fintwin.engine.errors import RequestError
    request_doc["seed"] = 4244
    runner.fail = RequestError("something new", "SOME_FUTURE_CODE")
    try:
        error = assert_error(post_json(client, "/scenarios/run", request_doc), 422, "INVALID_REQUEST")
    finally:
        runner.fail = None
    assert error["details"]["reason"] == "SOME_FUTURE_CODE"


def test_identical_concurrent_requests_compute_once(client, alexia, request_doc):
    import threading
    import time
    from concurrent.futures import ThreadPoolExecutor

    service = client.app.state.service
    calls = []

    def slow(profile, request):
        calls.append(1)
        time.sleep(0.3)
        return _json("examples/scenario-result.example.json")

    request_doc["seed"] = 31337
    barrier = threading.Barrier(4)

    def one(_):
        barrier.wait()
        return service.run_scenario(copy.deepcopy(request_doc), slow)

    with ThreadPoolExecutor(4) as pool:
        outcomes = list(pool.map(one, range(4)))
    assert len(calls) == 1
    assert len({data for data, _, _ in outcomes}) == 1 and sorted(hit for _, _, hit in outcomes) == [False, True, True, True]
    assert not service._locks  # nothing left behind


# ---- size limits --------------------------------------------------------------------------------

@pytest.fixture
def small_limits(tmp_path, monkeypatch):
    """An app whose JSON limit is 2 KB and upload limit 5 KB."""
    from dataclasses import replace

    from fintwin.api import app as app_module
    real = app_module.load_settings
    monkeypatch.setattr(app_module, "load_settings",
                        lambda d=None: replace(real(d), max_json_bytes=2000, max_upload_bytes=5000))
    app = create_app(tmp_path)
    app.dependency_overrides[get_scenario_runner] = lambda: FakeRunner()
    return TestClient(app)


def test_scenario_body_over_the_limit_is_413_before_reading(small_limits, request_doc):
    request_doc["tree"]["label"] = "x" * 5000
    error = assert_error(post_json(small_limits, "/scenarios/run", request_doc), 413, "INVALID_REQUEST")
    assert error["details"]["limit_bytes"] == 2000


def test_streamed_body_is_counted_without_content_length(small_limits):
    def chunks():
        for _ in range(10):
            yield b" " * 500  # no Content-Length header: chunked

    assert_error(small_limits.post("/scenarios/run", content=chunks()), 413, "INVALID_REQUEST")
    assert_error(small_limits.post("/profiles/dataset/P00001", content=chunks()), 413, "INVALID_REQUEST")


def test_dataset_body_over_the_limit_is_413(small_limits):
    body = json.dumps({"schema_version": "1.0.0", "answers": {"about.age": 30}, "pad": "x" * 3000})
    assert_error(small_limits.post("/profiles/dataset/P00001", content=body.encode()), 413, "INVALID_REQUEST")


def test_upload_limits_apply_to_the_ledger_and_to_the_answers_part(small_limits, answers_small):
    ledger = b"date,amount_chf,category\n" + b"2025-01-01,1,groceries\n" * 400
    assert_error(_upload(small_limits, ledger, answers_small), 413, "INVALID_REQUEST")
    big_answers = json.dumps({"schema_version": "1.0.0", "answers": {"about.age": 30}, "pad": "x" * 2500})
    error = assert_error(_upload(small_limits, b"date,amount_chf,category\n", big_answers.encode()), 413,
                         "INVALID_REQUEST")
    assert error["details"]["field"] == "answers"
    as_field = small_limits.post("/profiles/upload", files={"transactions": ("t.csv", b"a")},
                                 data={"answers": big_answers})
    assert_error(as_field, 413, "INVALID_REQUEST")


def test_413_carries_cors_headers(small_limits):
    response = small_limits.post("/scenarios/run", content=b"x" * 5000, headers={"origin": "http://localhost:3000"})
    assert response.status_code == 413 and response.headers["access-control-allow-origin"] == "http://localhost:3000"


# ---- transport ----------------------------------------------------------------------------------

def test_unknown_endpoint_and_method(client):
    assert_error(client.get("/nope"), 404, "NOT_FOUND")
    assert_error(client.post("/health"), 405, "INVALID_REQUEST")


def test_cors_allows_the_frontend_origins(client):
    for origin in ("http://localhost:3000", "http://localhost:5173"):
        response = client.get("/health", headers={"origin": origin})
        assert response.headers["access-control-allow-origin"] == origin
    other = client.get("/health", headers={"origin": "http://evil.example"})
    assert "access-control-allow-origin" not in other.headers
    preflight = client.options("/scenarios/run", headers={"origin": "http://localhost:5173",
                                                          "access-control-request-method": "POST",
                                                          "access-control-request-headers": "content-type"})
    assert preflight.status_code == 200
    assert preflight.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_cors_headers_are_also_on_errors(client):
    response = client.get("/sources/nope", headers={"origin": "http://localhost:3000"})
    assert response.status_code == 404
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"


# ---- real engine --------------------------------------------------------------------------------

@pytest.mark.integration
def test_run_with_the_real_scenario_result(tmp_path, example_request):
    pytest.importorskip("fintwin.analysis.assemble", reason="plan 04 is not on this branch")
    client = TestClient(create_app(tmp_path))  # no override: the real function
    assert client.post("/profiles/dataset/P00001").status_code == 200
    first = post_json(client, "/scenarios/run", example_request)
    assert first.status_code == 200, first.content[:500]
    assert_valid("scenario-result.schema.json", first.json())
    second = post_json(client, "/scenarios/run", example_request)
    assert second.headers["x-cache"] == "hit" and second.content == first.content
