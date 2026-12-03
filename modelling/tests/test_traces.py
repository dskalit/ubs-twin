"""Plan 04 §9: every expected-path item has a segment; every source in a trace is in ``sources``; placeholders are
listed as assumptions."""

from __future__ import annotations

import copy

import pytest
from engine_helpers import EXAMPLE_REQUEST, student_profile

from fintwin.analysis.assemble import scenario_result


@pytest.fixture(scope="module")
def result():
    req = copy.deepcopy(EXAMPLE_REQUEST)
    req.update({"n_paths": 200, "horizon_months": 48, "options": {**req["options"], "output_resolution": "month"}})
    return scenario_result(student_profile(), req, analysis_n_paths=200)


def inputs(result):
    for b in result["branches"]:
        for li in b["expected_path"]["line_items"]:
            for seg in li["segments"]:
                yield li, seg, seg["inputs"]


def test_every_item_has_segments_covering_months(result):
    for b in result["branches"]:
        months = b["expected_path"]["months"]
        for li in b["expected_path"]["line_items"]:
            assert len(li["segments"]) >= 1 and len(li["values"]) == len(months)
            assert all(seg["from_month"] <= seg["to_month"] and seg["formula"] for seg in li["segments"])
            active = [m for m, v in zip(months, li["values"], strict=True) if v != 0]
            if active:  # an item with an amount is explained in that month
                assert any(s["from_month"] <= active[0] <= s["to_month"] for s in li["segments"]), li["item_id"]


def test_every_traced_source_is_listed(result):
    listed = {s["source_id"] for s in result["sources"]}
    used = {i["source_id"] for _, _, ins in inputs(result) for i in ins if i["source_id"]}
    assert used and used <= listed
    for s in result["sources"]:
        assert s["citation"] and s["quality"] in {"official", "official_derived", "estimate", "placeholder"}


def test_placeholders_and_config_inputs_are_assumptions(result):
    names = {(a["name"], a["unit"]) for a in result["assumptions"]}
    flagged = {(i["name"], i["unit"]) for _, _, ins in inputs(result) for i in ins
               if i["quality"] in ("estimate", "placeholder") or i["origin"] == "config"}
    assert flagged and flagged <= names
    assert any(a["quality"] == "placeholder" for a in result["assumptions"])
    assert all(a["used_in"] for a in result["assumptions"] if a["origin"] != "reference" or a["name"] != "study materials not included")


def test_assumptions_are_unique_and_sorted(result):
    keys = [(a["name"], str(a["value"]), a["unit"], a["origin"], a["source_id"]) for a in result["assumptions"]]
    assert len(keys) == len(set(keys))
    assert [a["name"] for a in result["assumptions"]] == sorted(a["name"] for a in result["assumptions"])
