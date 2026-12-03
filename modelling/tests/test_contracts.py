"""Contract tests (plan 05 §5): examples validate, enums exist, maps_to targets exist."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from fintwin.api import cli
from fintwin.api.contracts import schema_property, validate_contracts

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = REPO_ROOT / "contracts"
EXAMPLES = sorted((CONTRACTS / "examples").glob("*.example.json"))


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def dump(path: Path, data) -> None:
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


@pytest.fixture
def contracts_copy(tmp_path: Path) -> Path:
    target = tmp_path / "contracts"
    shutil.copytree(CONTRACTS, target)
    return target


def errors_in(directory: Path) -> str:
    # catalogue ids come from the real reference-data of the repository
    return "\n".join(validate_contracts(directory, REPO_ROOT / "reference-data"))


def test_real_contracts_are_valid():
    assert validate_contracts(CONTRACTS, REPO_ROOT / "reference-data") == []


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda p: p.name)
def test_every_example_validates_against_its_schema(example):
    schema = load(CONTRACTS / example.name.replace(".example.json", ".schema.json"))
    Draft202012Validator.check_schema(schema)
    errors = list(Draft202012Validator(schema).iter_errors(load(example)))
    assert errors == [], errors[:3]


def test_every_schema_has_an_example():
    names = {p.name.removesuffix(".schema.json") for p in CONTRACTS.glob("*.schema.json")}
    assert names == {p.name.removesuffix(".example.json") for p in EXAMPLES}


def test_questionnaire_maps_to_targets_exist_in_profile_schema():
    profile = load(CONTRACTS / "profile.schema.json")
    targets = [q["maps_to"] for s in load(CONTRACTS / "questionnaire.json")["sections"]
               for q in s["questions"] if q.get("maps_to")]
    assert len(targets) > 20
    assert [t for t in targets if not schema_property(profile, t)] == []


def test_schema_property_walks_refs_and_rejects_unknown_paths():
    profile = load(CONTRACTS / "profile.schema.json")
    assert schema_property(profile, "context.household.adults")
    assert schema_property(profile, "state.debts") and schema_property(profile, "goals")
    assert not schema_property(profile, "context.household.pets")
    assert not schema_property(profile, "nothing")


def test_example_request_fixture_has_known_templates(example_request):
    templates = {t["id"] for t in load(CONTRACTS / "event-catalog.json")["templates"]}
    assert example_request["tree"]["children"]
    assert {"start_job", "start_studies", "move"} <= templates


# ---- the checks bite --------------------------------------------------------------------------

def test_schema_violation_in_example_is_reported(contracts_copy):
    path = contracts_copy / "examples" / "scenario-request.example.json"
    data = load(path)
    data["seed"] = "zero"
    dump(path, data)
    assert "scenario-request.example.json" in errors_in(contracts_copy)


def test_wrong_maps_to_is_reported(contracts_copy):
    path = contracts_copy / "questionnaire.json"
    data = load(path)
    data["sections"][0]["questions"][0]["maps_to"] = "context.shoe_size"
    dump(path, data)
    assert "maps_to 'context.shoe_size' does not exist" in errors_in(contracts_copy)


def test_unknown_template_param_and_choice_in_request_are_reported(contracts_copy):
    path = contracts_copy / "examples" / "scenario-request.example.json"
    data = load(path)
    event = data["tree"]["children"][0]["events"][0]
    event["params"]["city_id"] = "gotham"
    event["params"]["colour"] = "blue"
    data["tree"]["children"][1]["events"][0]["template"] = "win_lottery"
    dump(path, data)
    text = errors_in(contracts_copy)
    assert "value 'gotham' is not an allowed option" in text
    assert "unknown parameter 'colour'" in text
    assert "unknown template 'win_lottery'" in text


def test_unknown_answer_id_and_option_in_answers_are_reported(contracts_copy):
    path = contracts_copy / "examples" / "questionnaire-answers.example.json"
    data = load(path)
    data["answers"]["about.shoe_size"] = 42
    data["answers"]["about.housing_rooms"] = "castle"
    data["answers"]["goals.list"][0]["type"] = "yacht"
    dump(path, data)
    text = errors_in(contracts_copy)
    assert "unknown question id 'about.shoe_size'" in text
    assert "'castle' is not an allowed option" in text
    assert "'yacht' is not an allowed option" in text


def test_unknown_options_source_kind_is_reported(contracts_copy):
    path = contracts_copy / "event-catalog.json"
    data = load(path)
    data["templates"][2]["params"][0]["options_source"] = "catalog:planets"
    dump(path, data)
    assert "options_source 'catalog:planets'" in errors_in(contracts_copy)


def test_catalogue_id_in_profile_example_must_exist(contracts_copy):
    path = contracts_copy / "examples" / "profile.example.json"
    data = load(path)
    data["context"]["city_id"] = "gotham"
    dump(path, data)
    assert "city_id 'gotham' is not in the cities catalogue" in errors_in(contracts_copy)


def test_missing_example_and_version_mismatch_are_reported(contracts_copy):
    (contracts_copy / "examples" / "error.example.json").unlink()
    path = contracts_copy / "questionnaire.json"
    data = load(path)
    data["schema_version"] = "2.0.0"
    dump(path, data)
    text = errors_in(contracts_copy)
    assert "no example examples/error.example.json" in text
    assert "schema_version differs" in text


def test_minor_version_of_one_document_is_allowed(contracts_copy):
    path = contracts_copy / "event-catalog.json"
    data = load(path)
    data["schema_version"] = "1.7.0"
    dump(path, data)
    assert "schema_version differs" not in errors_in(contracts_copy)


# ---- CLI --------------------------------------------------------------------------------------

def test_cli_validate_contracts_ok(capsys):
    assert cli.main(["validate-contracts"]) == 0
    assert "0 error(s)" in capsys.readouterr().out


def test_cli_validate_contracts_fails_on_broken_contracts(contracts_copy, capsys):
    (contracts_copy / "examples" / "error.example.json").write_text("{}", encoding="utf-8")
    assert cli.main(["validate-contracts", "--contracts-dir", str(contracts_copy)]) == 1
    assert "ERROR" in capsys.readouterr().err
