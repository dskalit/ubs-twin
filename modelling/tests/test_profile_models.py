"""The pydantic models mirror contracts/profile.schema.json (plan 01 §9)."""

from __future__ import annotations

import copy
import json

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from fintwin.profile.models import Profile

EXAMPLE = "contracts/examples/profile.example.json"


@pytest.fixture(scope="module")
def example(repo_root):
    return json.loads((repo_root / EXAMPLE).read_text(encoding="utf-8"))


def test_example_parses(example):
    profile = Profile.model_validate(example)
    assert profile.profile_id == "P00001"
    assert len(profile.categories) == 15
    assert profile.categories[0].class_ == "income"


def test_example_round_trips_unchanged(example):
    profile = Profile.model_validate(example)
    assert profile.to_json_dict(rounded=False) == example


def test_serialised_example_is_schema_valid(repo_root, example):
    schema = json.loads((repo_root / "contracts" / "profile.schema.json").read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    doc = Profile.model_validate(example).to_json_dict()
    assert list(validator.iter_errors(doc)) == []


@pytest.mark.parametrize("path,value", [
    (("as_of_month",), "2026-13"),
    (("profile_id",), "X1"),
    (("context", "canton"), "vd"),
    (("preferences", "lifestyle_multiplier"), 2),
    (("preferences", "spending_flexibility_pct"), 15),
    (("confidence", "overall"), 1.2),
    (("peer_group", "fallback_level"), "region"),
])
def test_invalid_values_are_rejected(example, path, value):
    bad = copy.deepcopy(example)
    node = bad
    for part in path[:-1]:
        node = node[part]
    node[path[-1]] = value
    with pytest.raises(ValidationError):
        Profile.model_validate(bad)


def test_unknown_field_is_rejected(example):
    bad = copy.deepcopy(example)
    bad["extra"] = 1
    with pytest.raises(ValidationError):
        Profile.model_validate(bad)
