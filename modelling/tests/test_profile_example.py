"""The built profile of P00001 has the structure of contracts/examples/profile.example.json (plan 01 §10)."""

from __future__ import annotations

import json

import pytest


def shape(node):
    """Recursive key / type skeleton; ``None`` and numbers are leniently typed."""
    if isinstance(node, dict):
        if set(node) >= {"table", "metric", "stat", "keys"}:  # the keys of a reference are free-form
            return {k: shape(v) if k != "keys" else "keys" for k, v in node.items()}
        return {k: shape(v) for k, v in node.items()}
    if isinstance(node, list):
        return [shape(v) for v in node[:1]]
    if node is None:
        return None
    if isinstance(node, bool):
        return "bool"
    if isinstance(node, (int, float)):
        return "number"
    return "str"


def compatible(built, example, path="") -> list[str]:
    """Differences between two skeletons, ignoring places where either side is null."""
    if built is None or example is None:
        return []
    if isinstance(built, dict) and isinstance(example, dict):
        problems = [f"{path}/{k}: missing in built profile" for k in example.keys() - built.keys()]
        problems += [f"{path}/{k}: not in example" for k in built.keys() - example.keys()]
        for k in built.keys() & example.keys():
            problems += compatible(built[k], example[k], f"{path}/{k}")
        return problems
    if isinstance(built, list) and isinstance(example, list):
        return compatible(built[0], example[0], path + "[]") if built and example else []
    return [] if built == example else [f"{path}: {built!r} vs {example!r}"]


@pytest.fixture(scope="module")
def example(repo_root):
    return json.loads((repo_root / "contracts" / "examples" / "profile.example.json").read_text(encoding="utf-8"))


def test_top_level_structure_matches(alexia_profile, example):
    built = alexia_profile.to_json_dict()
    assert list(built) == list(example)  # same keys in the same order
    for section in ("history", "state", "context", "preferences", "peer_group", "confidence"):
        assert compatible(shape(built[section]), shape(example[section]), section) == []
    assert (built["profile_id"], built["display_name"], built["source"]) == ("P00001", "Alexia", "dataset")
    assert built["as_of_month"] == example["as_of_month"] == "2026-12"
    assert built["history"]["months_used"] == 24 and built["history"]["transactions_used"] == 454
    assert built["context"]["age"] == 21 and built["context"]["canton"] == "VD"
    assert built["peer_group"]["key"] == "student|*" and built["peer_group"]["size"] == 39


def test_categories_match_the_example(alexia_profile, example):
    built = alexia_profile.to_json_dict()["categories"]
    assert [c["category"] for c in built] == [c["category"] for c in example["categories"]]
    for mine, theirs in zip(built, example["categories"], strict=True):
        for key in ("label", "ledger_categories", "class", "model", "direction", "flexible"):
            assert mine[key] == theirs[key], (mine["category"], key)
        assert list(mine) == list(theirs)
        assert compatible(shape(mine["stream"]), shape(theirs["stream"])) == []
        assert compatible(shape(mine["event"]), shape(theirs["event"])) == []
        assert (mine["stream"] is None) == (theirs["stream"] is None)
        assert (mine["event"] is None) == (theirs["event"] is None)
    assert set(alexia_profile.to_json_dict()["confidence"]["by_category"]) == {c["category"] for c in example["categories"]}


def test_goals_match_the_example_exactly(alexia_profile, example):
    assert alexia_profile.to_json_dict()["goals"] == example["goals"]


def test_personal_factors_have_the_example_structure(alexia_profile, example):
    built = {c["category"]: c for c in alexia_profile.to_json_dict()["categories"]}
    for name in ("rent", "health_insurance", "transport"):
        theirs = next(c for c in example["categories"] if c["category"] == name)["personal_factor"]
        assert compatible(shape(built[name]["personal_factor"]), shape(theirs)) == []
    transport = built["transport"]["personal_factor"]  # transport table has real data (city reference, Lausanne)
    assert transport["reference"]["table"] == "transport" and transport["reference"]["source_id"] != "placeholder"
