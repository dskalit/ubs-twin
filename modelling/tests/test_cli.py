"""CLI commands (plan 05 §3, §5): the files they write validate against the contract schemas. The scenario
computation is faked (plan 04 is built in parallel); one ``integration`` test uses the real function."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from fintwin.api import cli
from fintwin.api.app import create_app

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts"


def _load(name: str) -> dict:
    return json.loads((CONTRACTS / name).read_text(encoding="utf-8"))


def _assert_valid(schema: str, document) -> None:
    errors = [e.message[:150] for e in Draft202012Validator(_load(schema)).iter_errors(document)]
    assert not errors, errors[:3]


@pytest.fixture
def cache(tmp_path) -> list[str]:
    """``--cache-dir`` arguments of a fresh cache."""
    return ["--cache-dir", str(tmp_path / "cache")]


@pytest.fixture
def fake_runner(monkeypatch):
    calls = []

    def runner(profile, request):
        calls.append(profile.profile_id)
        result = _load("examples/scenario-result.example.json")
        result["profile_id"] = profile.profile_id
        return result

    monkeypatch.setattr(cli, "get_scenario_runner", lambda: runner)
    return calls


def test_profile_dataset(tmp_path, cache, capsys):
    out = tmp_path / "profile.json"
    assert cli.main([*cache, "profile", "--dataset", "P00001", "--out", str(out)]) == 0
    profile = json.loads(out.read_text(encoding="utf-8"))
    _assert_valid("profile.schema.json", profile)
    assert profile["profile_id"] == "P00001"
    assert str(out) in capsys.readouterr().out


def test_profile_dataset_with_answers(tmp_path, cache):
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps({"schema_version": "1.0.0", "answers": {"about.household_adults": 2}}))
    out = tmp_path / "profile.json"
    assert cli.main([*cache, "profile", "--dataset", "P00001", "--answers", str(answers), "--out", str(out)]) == 0
    assert json.loads(out.read_text())["context"]["household"]["adults"] == 2


def test_profile_upload(tmp_path, cache, ledger_small, answers_small):
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps(answers_small))
    out = tmp_path / "profile.json"
    assert cli.main([*cache, "profile", "--upload", str(ledger_small), "--answers", str(answers),
                     "--out", str(out)]) == 0
    profile = json.loads(out.read_text(encoding="utf-8"))
    _assert_valid("profile.schema.json", profile)
    assert profile["profile_id"].startswith("U-") and profile["source"] == "upload"


def test_profile_errors(tmp_path, cache, ledger_small, capsys):
    out = str(tmp_path / "p.json")
    assert cli.main([*cache, "profile", "--dataset", "P99999", "--out", out]) == 2
    assert "NOT_FOUND" in capsys.readouterr().err
    assert cli.main([*cache, "profile", "--upload", str(ledger_small), "--out", out]) == 2  # no answers
    assert cli.main([*cache, "profile", "--upload", str(tmp_path / "missing.csv"), "--answers",
                     str(tmp_path / "missing.json"), "--out", out]) == 2
    bad = tmp_path / "bad.json"
    bad.write_text("{nope")
    assert cli.main([*cache, "profile", "--dataset", "P00001", "--answers", str(bad), "--out", out]) == 2
    assert "BAD_JSON" in capsys.readouterr().err
    no_cash = tmp_path / "no_cash.json"
    no_cash.write_text(json.dumps({"about.age": 30}))
    assert cli.main([*cache, "profile", "--upload", str(ledger_small), "--answers", str(no_cash),
                     "--out", out]) == 2
    assert "PROFILE_INPUT_ERROR" in capsys.readouterr().err
    assert not Path(out).exists()


def test_profile_needs_exactly_one_source(tmp_path, cache):
    with pytest.raises(SystemExit) as exc:
        cli.main([*cache, "profile", "--out", str(tmp_path / "p.json")])
    assert exc.value.code == 2


def test_run_writes_a_valid_result_identical_to_the_api(tmp_path, cache, fake_runner):
    request = tmp_path / "request.json"
    request.write_text((CONTRACTS / "examples" / "scenario-request.example.json").read_text(encoding="utf-8"))
    out = tmp_path / "result.json"
    assert cli.main([*cache, "run", "--request", str(request), "--out", str(out)]) == 0  # builds P00001 itself
    _assert_valid("scenario-result.schema.json", json.loads(out.read_text(encoding="utf-8")))
    assert fake_runner == ["P00001"]
    again = tmp_path / "again.json"
    assert cli.main([*cache, "run", "--request", str(request), "--out", str(again)]) == 0
    assert again.read_bytes() == out.read_bytes() and fake_runner == ["P00001"]  # served from the cache
    # same cache folder, same bytes as the API
    api = TestClient(create_app(cache[1]))
    served = api.post("/scenarios/run", content=request.read_bytes())
    assert served.headers["x-cache"] == "hit" and served.content == out.read_bytes()


def test_run_errors(tmp_path, cache, fake_runner, capsys):
    out = str(tmp_path / "result.json")
    assert cli.main([*cache, "run", "--request", str(tmp_path / "missing.json"), "--out", out]) == 2
    bad = tmp_path / "bad.json"
    bad.write_text("[")
    assert cli.main([*cache, "run", "--request", str(bad), "--out", out]) == 2
    assert "BAD_JSON" in capsys.readouterr().err
    unknown = tmp_path / "unknown.json"
    unknown.write_text(json.dumps({**_load("examples/scenario-request.example.json"), "profile_id": "U-12345678"}))
    assert cli.main([*cache, "run", "--request", str(unknown), "--out", out]) == 2
    assert "NOT_FOUND" in capsys.readouterr().err
    invalid = _load("examples/scenario-request.example.json")
    event = next(e for n in invalid["tree"]["children"] for e in n["events"] if e["template"] == "start_studies")
    event["params"]["level"] = "doctorate"
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps(invalid))
    assert cli.main([*cache, "run", "--request", str(path), "--out", out]) == 2  # builds P00001 itself
    assert "INVALID_PARAMS" in capsys.readouterr().err
    assert fake_runner == [] and not Path(out).exists()


def test_validate_contracts_still_works(capsys):
    assert cli.main(["validate-contracts"]) == 0
    assert "0 error(s)" in capsys.readouterr().out


@pytest.mark.integration
def test_run_with_the_real_scenario_result(tmp_path, cache):
    pytest.importorskip("fintwin.analysis.assemble", reason="plan 04 is not on this branch")
    out = tmp_path / "result.json"
    request = CONTRACTS / "examples" / "scenario-request.example.json"
    assert cli.main([*cache, "run", "--request", str(request), "--out", str(out)]) == 0
    _assert_valid("scenario-result.schema.json", json.loads(out.read_text(encoding="utf-8")))
