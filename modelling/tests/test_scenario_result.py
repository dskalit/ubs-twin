"""Entry point ``scenario_result``: schema validity, determinism, options, text and funding-gap sentence."""

from __future__ import annotations

import copy
import json

import pytest
from engine_helpers import EXAMPLE_REQUEST, employed_profile, make_request, node, student_profile
from jsonschema import Draft202012Validator

from fintwin.analysis.assemble import scenario_result

SCHEMA = json.loads((__import__("pathlib").Path(__file__).resolve().parents[2] / "contracts"
                     / "scenario-result.schema.json").read_text("utf-8"))


def errors(doc):
    return [f"{list(e.absolute_path)}: {e.message[:150]}" for e in Draft202012Validator(SCHEMA).iter_errors(doc)]


def small_request(**kw):
    req = copy.deepcopy(EXAMPLE_REQUEST)
    req.update({"n_paths": 200, "horizon_months": 48, **kw})
    return req


def test_example_request_for_p00001_is_schema_valid(example_result):
    assert errors(example_result) == []
    assert [b["branch_id"] for b in example_result["branches"]] == [
        "baseline", "root/work_now", "root/masters/job_lausanne", "root/masters/job_zurich"]
    assert example_result["baseline_branch_id"] == "baseline"
    assert example_result["profile_id"] == "P00001" and example_result["request_id"] == "example-alexia-1"
    json.dumps(example_result, allow_nan=False)


def test_structure_of_branches(example_result):
    base, *others = example_result["branches"]
    assert base["summary"]["delta_vs_baseline"] is None and base["text"]["comparison"] is None
    for b in others:
        assert b["summary"]["delta_vs_baseline"] is not None and b["text"]["comparison"]
        assert b["text"]["headline"].startswith("Median net worth in ")
    for b in example_result["branches"]:
        assert b["series"]["months"][-1] == b["expected_path"]["months"][-1]
        assert b["uncertainty_breakdown"]["sources"] and b["value_of_information"]
        assert abs(sum(s["share"] for s in b["uncertainty_breakdown"]["sources"]) - 1) < 1e-3
        assert len(b["text"]["goal_lines"]) == len(b["summary"]["goals"])
    assert set(example_result["confidence"]["habits_share_by_branch"]) == {b["branch_id"] for b in example_result["branches"]}


def test_determinism_identical_bytes(alexia_profile, example_request, example_result):
    again = scenario_result(alexia_profile, example_request)
    a = json.dumps(example_result, sort_keys=False, separators=(",", ":"))
    assert a == json.dumps(again, sort_keys=False, separators=(",", ":"))


def test_options_switch_off_the_extras():
    profile = student_profile()
    opts = {"include_expected_path": False, "include_uncertainty_breakdown": False,
            "include_value_of_information": False}
    res = scenario_result(profile, small_request(options=opts))
    assert errors(res) == []
    for b in res["branches"]:
        assert b["expected_path"] is None and b["uncertainty_breakdown"] is None and b["value_of_information"] == []
        assert b["text"]["uncertainty"] is None
    assert set(res["confidence"]["habits_share_by_branch"].values()) == {None}
    assert res["sources"]  # sources still come from the compiled timelines


def test_quantiles_and_resolution_follow_the_request():
    profile = student_profile()
    res = scenario_result(profile, small_request(options={"quantiles": [10, 50, 90], "output_resolution": "month"}))
    assert errors(res) == []
    b = res["branches"][1]
    assert list(b["summary"]["net_worth_end"]) == ["p10", "p50", "p90"] and len(b["series"]["months"]) == 48
    assert "90 %" in b["text"]["headline"]  # the sentence does not depend on the requested quantiles


def test_funding_gap_sentence_only_when_there_is_a_gap(example_result):
    base = example_result["branches"][0]
    assert "funding gap" in base["text"]["headline"]
    rich = employed_profile(cash=500_000.0)
    res = scenario_result(rich, make_request(rich, node("root"), n_paths=200, horizon=24), analysis_n_paths=200)
    assert "funding gap" not in res["branches"][0]["text"]["headline"]
    assert errors(res) == []


def test_warnings_carry_branch_ids(example_result):
    assert any(w["code"] == "CREDIT_LIMIT_REACHED" and w["branch_id"] == "baseline" for w in example_result["warnings"])
    assert example_result["warnings"] == sorted(example_result["warnings"], key=lambda w: (w["code"], w["message"], w.get("branch_id", "")))


def test_single_baseline_request():
    profile = employed_profile()
    res = scenario_result(profile, make_request(profile, n_paths=200, horizon=24), analysis_n_paths=200)
    assert [b["branch_id"] for b in res["branches"]] == ["baseline"] and errors(res) == []


def test_invalid_request_raises_engine_error():
    from fintwin.engine.errors import RequestError

    with pytest.raises(RequestError):
        scenario_result(student_profile(), {"profile_id": "P00001"})
