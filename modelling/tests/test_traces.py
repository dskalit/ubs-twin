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
    assert all(a["used_in"] for a in result["assumptions"] if a["name"] != "study materials not included")


def test_assumptions_are_unique_and_sorted(result):
    keys = [(a["name"], str(a["value"]), a["unit"], a["origin"], a["source_id"]) for a in result["assumptions"]]
    assert len(keys) == len(set(keys))
    assert [a["name"] for a in result["assumptions"]] == sorted(a["name"] for a in result["assumptions"])


def test_segments_that_apply_an_index_list_its_long_run_mean_with_source(result):
    n_price = n_wage = 0
    for _, seg, ins in inputs(result):
        names = {i["name"]: i for i in ins}
        if "price index" in seg["formula"]:
            n_price += 1
            assert names["long-run inflation (mean)"]["source_id"] == "fso_cpi_2025"
        if "wage index" in seg["formula"] or "net pay" in seg["formula"]:
            n_wage += 1
            assert names["long-run wage growth (mean)"]["source_id"] == "fso_wage_index_2025"
    assert n_price > 10 and n_wage > 3


def test_assumptions_list_defaults_and_the_job_loss_hazard(result):
    by_name = {a["name"]: a for a in result["assumptions"]}
    deductible = by_name["health insurance deductible of adults and young adults (default, not asked)"]
    assert deductible["value"] == 300.0 and deductible["quality"] == "config" and deductible["used_in"]
    hazards = [a for n, a in by_name.items() if n.startswith("monthly job-loss hazard")]
    assert hazards and all("upper bound" in a["name"] for a in hazards)
    assert all(a["quality"] in ("estimate", "placeholder", "config") for a in result["assumptions"])
