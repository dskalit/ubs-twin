"""Plan 09 §7: goal readings, conflict lines, comparison with any branch, break-even, cash low, balance subset.

Hand-made runs with known answers (fake runs as in test_summary) plus end-to-end checks on the example profile.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from engine_helpers import EXAMPLE_REQUEST, make_request, student_profile
from jsonschema import Draft202012Validator

from fintwin.analysis.assemble import scenario_result
from fintwin.analysis.goals import goal_conflicts, goal_results, paired_delta
from fintwin.analysis.summary import break_even, cash_low
from fintwin.api.errors import from_exception
from fintwin.engine.errors import RequestError
from fintwin.engine.request import parse_request
from fintwin.engine.run import run_request
from fintwin.explain import text
from fintwin.profile.models import Goal

SCHEMA = json.loads((Path(__file__).resolve().parents[2] / "contracts" / "scenario-result.schema.json")
                    .read_text("utf-8"))


def months(T, start=2027):
    return [f"{start + (k // 12)}-{k % 12 + 1:02d}" for k in range(T)]


def run_from(cash, inv=None, debt=None, branch_id="b"):
    """A run-like object (cash ``(N, T)``) with the attributes the analysis reads."""
    cash = np.asarray(cash, dtype=float)
    inv = np.zeros_like(cash) if inv is None else inv
    debt = np.zeros_like(cash) if debt is None else debt
    return SimpleNamespace(cash=cash, investments=inv, debt=debt, liquid=cash + inv, net_worth=cash + inv - debt,
                           months=months(cash.shape[1]), branch_id=branch_id)


def goal(target, month, gid="g1", name="Savings"):
    return Goal(goal_id=gid, name=name, type="other", target_chf=target, target_month=month, priority="high")


# --- G4: readings on a known case ---------------------------------------------------------------------------

def test_constant_liquid_gives_exact_gap_and_month():
    run = run_from(np.full((50, 24), 1000.0), inv=np.full((50, 24), 50.0))  # liquid = 1,050 in every month
    above, below, outside = goal_results([goal(1000.0, "2028-06", "a"), goal(2000.0, "2028-06", "b"),
                                          goal(500.0, "2031-01", "c")], run, (10, 50, 90))
    assert above.liquid_at_target == {"p10": 1050.0, "p50": 1050.0, "p90": 1050.0}
    assert above.median_gap_chf == -50.0  # negative: above the target
    assert above.month_median_reaches_target == "2027-01"  # already in the first month
    assert below.median_gap_chf == 950.0 and below.month_median_reaches_target is None
    assert outside.liquid_at_target is None and outside.median_gap_chf is None
    assert outside.month_median_reaches_target is None and not outside.in_horizon
    js = above.to_json()
    assert js["liquid_at_target"]["p50"] == 1050.0 and js["median_gap_chf"] == -50.0


def test_month_median_reaches_target_on_a_ramp():
    cash = np.tile(np.arange(24) * 100.0, (30, 1))  # median = 100 t
    r = goal_results([goal(1000.0, "2028-12")], run_from(cash))[0]  # target month index 23
    assert r.month_median_reaches_target == "2027-11"  # t = 10 is the first month with 1,000
    assert r.median_gap_chf == 1000.0 - 2300.0


def test_goal_readings_use_the_requested_quantiles_in_the_result():
    req = copy.deepcopy(EXAMPLE_REQUEST)
    req.update({"n_paths": 200, "horizon_months": 48, "options": {**req["options"], "quantiles": [10, 50, 90]}})
    res = scenario_result(student_profile(), req)
    for b in res["branches"]:
        g = b["summary"]["goals"][0]
        assert set(g["liquid_at_target"]) == set(b["summary"]["net_worth_end"]) == {"p10", "p50", "p90"}


# --- G4: standard error and conflict lines ------------------------------------------------------------------

def liquid_pair(n, hits_branch, hits_ref):
    """Branch and reference of ``n`` paths, constant over 12 months; the first ``hits_*`` paths reach 100."""
    def mk(hits):
        cash = np.zeros((n, 12))
        cash[:hits] = 100.0
        return run_from(cash)
    return mk(hits_branch), mk(hits_ref)


def test_paired_standard_error_is_sd_of_the_indicator_difference():
    branch, ref = liquid_pair(100, 40, 70)  # paired: the 40 hits are among the 70
    goals = [goal(100.0, "2027-12")]
    bg, rg = goal_results(goals, branch), goal_results(goals, ref)
    item = paired_delta(branch, ref, bg, rg)["goal_probability_differences"][0]
    d = np.r_[np.full(30, -1.0), np.zeros(70)]
    assert item["difference"] == pytest.approx(-0.3)
    assert item["mc_standard_error"] == pytest.approx(d.std(ddof=1) / 10, abs=1e-5)


def conflicts(n, hits_branch, hits_ref):
    branch, ref = liquid_pair(n, hits_branch, hits_ref)
    goals = [goal(100.0, "2027-12")]
    return goal_conflicts(branch, ref, goal_results(goals, branch), goal_results(goals, ref))


def test_conflict_for_a_large_drop():
    found = conflicts(1000, 400, 900)
    assert len(found) == 1 and found[0]["p"] == 0.4 and found[0]["p_ref"] == 0.9


def test_no_conflict_below_the_threshold():
    assert conflicts(1000, 800, 900) == []  # 10 points
    assert conflicts(1000, 900, 900) == []
    assert conflicts(1000, 950, 900) == []  # higher on this path


def test_threshold_is_inclusive_at_15_points():
    assert len(conflicts(1000, 750, 900)) == 1


def test_no_conflict_within_two_standard_errors():
    # 20 paths: a drop of 3 paths = 15 points, but se of the paired difference is about 0.082 (2 se = 0.16)
    assert conflicts(20, 14, 17) == []
    assert len(conflicts(20, 5, 17)) == 1


def test_conflict_line_template():
    assert text.conflict_line("House", "2030-06", 0.34, 0.71, "Nothing changes") == \
        "'House' by 2030-06: chance 34 % on this path vs 71 % on 'Nothing changes' (37 points lower)."
    assert text.conflict_line("House", "2030-06", 0.001, 0.999, "A") == \
        "'House' by 2030-06: chance <1 % on this path vs >99 % on 'A' (100 points lower)."
    for banned in ("reached", "not reached"):
        assert banned not in text.conflict_line("House", "2030-06", 0.2, 0.7, "A")


def small_request(**opts):
    req = copy.deepcopy(EXAMPLE_REQUEST)
    req.update({"n_paths": 200, "horizon_months": 48, "options": {**req["options"], **opts}})
    return req


# --- G5: comparison with any branch -------------------------------------------------------------------------

@pytest.fixture(scope="module")
def default_result():
    return scenario_result(student_profile(), small_request())


@pytest.fixture(scope="module")
def vs_work_now():
    return scenario_result(student_profile(), small_request(compare_to="root/work_now"))


def by_id(res):
    return {b["branch_id"]: b for b in res["branches"]}


def test_result_is_schema_valid_and_version_1_3_0(default_result, vs_work_now):
    validator = Draft202012Validator(SCHEMA)
    for res in (default_result, vs_work_now):
        assert res["schema_version"] == "1.3.0"
        assert [e.message for e in validator.iter_errors(res)] == []


def test_compare_to_baseline_gives_the_numbers_of_delta_vs_baseline():
    res = scenario_result(student_profile(), small_request(compare_to="baseline"))
    for b in res["branches"]:
        s = b["summary"]
        if b["is_baseline"]:
            assert s["delta_vs_baseline"] is None and s["delta_vs_reference"] is None
            assert s["break_even"] is None and b["text"]["comparison_reference"] is None
            continue
        ref = dict(s["delta_vs_reference"])
        assert ref.pop("reference_branch_id") == "baseline"
        ref["p_better_than_baseline"] = ref.pop("p_better_than_reference")
        assert ref == s["delta_vs_baseline"]
        assert s["break_even"]["against"] == "baseline"
        assert b["text"]["comparison_reference"].startswith("Compared with 'Nothing changes': median difference")


def test_without_compare_to_there_is_no_reference_delta(default_result):
    for b in default_result["branches"]:
        assert b["summary"]["delta_vs_reference"] is None and b["text"]["comparison_reference"] is None
        assert b["is_baseline"] == (b["summary"]["break_even"] is None)


def test_compare_to_another_branch(vs_work_now):
    branches = by_id(vs_work_now)
    ref = branches["root/work_now"]["summary"]
    assert ref["delta_vs_reference"] is None and ref["break_even"] is None
    assert branches["root/work_now"]["text"]["comparison_reference"] is None
    assert branches["root/work_now"]["text"]["conflict_lines"] == []
    other = branches["root/masters/job_zurich"]["summary"]
    assert other["delta_vs_reference"]["reference_branch_id"] == "root/work_now"
    assert other["break_even"]["against"] == "root/work_now"
    assert "Start working now" in branches["root/masters/job_zurich"]["text"]["comparison_reference"]
    # the baseline is compared too, and delta_vs_baseline stays what it was
    base = branches["baseline"]
    assert base["summary"]["delta_vs_reference"]["reference_branch_id"] == "root/work_now"
    assert base["summary"]["delta_vs_baseline"] is None and base["summary"]["break_even"]["against"] == "root/work_now"


def test_conflict_line_of_the_baseline_against_the_working_branch(vs_work_now):
    base = by_id(vs_work_now)["baseline"]
    lines = base["text"]["conflict_lines"]
    assert len(lines) == 1 and "on 'Start working now'" in lines[0] and "points lower" in lines[0]
    assert lines[0].startswith("'Emergency savings' by 2029-12: chance ")


def test_default_conflict_lines_compare_with_the_baseline(default_result):
    assert all(b["text"]["conflict_lines"] == [] for b in default_result["branches"])  # nothing is worse than baseline


def test_unknown_compare_to_is_an_invalid_request_naming_the_param():
    profile = student_profile()
    doc = make_request(profile, options={"compare_to": "root/nope"})
    with pytest.raises(RequestError) as exc:
        parse_request(doc, profile)
    err = from_exception(exc.value)
    assert err.code == "INVALID_REQUEST" and err.status == 422
    assert err.details["param"] == "options.compare_to"
    assert "root/nope" in err.message


def test_compare_to_must_look_like_a_branch_id():
    profile = student_profile()
    with pytest.raises(RequestError) as exc:
        parse_request(make_request(profile, options={"compare_to": "Not A Branch"}), profile)
    assert exc.value.code == "INVALID_REQUEST"


def test_old_and_new_request_versions_are_accepted():
    profile = student_profile()
    for version in ("1.0.0", "1.1.0"):
        parse_request(make_request(profile, schema_version=version), profile)
    with pytest.raises(RequestError):
        parse_request(make_request(profile, schema_version="2.0.0"), profile)
    old = scenario_result(profile, make_request(profile, n_paths=200, horizon=24))
    assert old["schema_version"] == "1.3.0" and set(old["branches"][0]["series"]) >= {"months", "cash", "liquid"}


# --- G5: break-even and cash low on constructed cases -------------------------------------------------------

def test_break_even_month_is_the_first_month_of_the_final_non_negative_stretch():
    ref = run_from(np.zeros((40, 30)), branch_id="ref")
    t = np.arange(30)
    run = run_from(np.tile((t - 10) * 10.0, (40, 1)))  # difference -100 ... -10, then 0 from month 10
    assert break_even(run, ref) == {"against": "ref", "month": "2027-11"}
    dip = np.tile(np.where(t == 20, -5.0, 50.0), (40, 1))  # negative once, in month 20, then positive again
    assert break_even(run_from(dip), ref)["month"] == "2028-10"  # month index 21
    always = run_from(np.full((40, 30), 1.0))
    assert break_even(always, ref)["month"] == "2027-01"
    never = run_from(np.tile(np.where(t < 29, 100.0, -1.0), (40, 1)))
    assert break_even(never, ref) == {"against": "ref", "month": None}


def test_break_even_uses_the_median_of_the_paired_difference():
    ref = run_from(np.zeros((41, 12)), branch_id="ref")
    cash = np.zeros((41, 12))
    cash[:20, :] = -50.0  # 20 paths worse, 21 paths better: the median difference is positive
    cash[20:, :] = 10.0
    assert break_even(run_from(cash), ref)["month"] == "2027-01"
    cash[:21, :] = -50.0  # now 21 paths are worse
    assert break_even(run_from(cash), ref)["month"] is None


def test_cash_low_is_the_month_of_the_lowest_median():
    t = np.arange(24)
    run = run_from(np.tile((t - 7.0) ** 2 * 10.0 - 500.0, (20, 1)))
    assert cash_low(run) == {"month": "2027-08", "median_chf": -500.0}


def test_cash_low_is_on_monthly_data_even_for_yearly_output():
    profile = student_profile()
    res = scenario_result(profile, small_request(output_resolution="year"))
    out = run_request(small_request(), profile)
    for b, o in zip(res["branches"], out.outcomes, strict=True):
        assert len(b["series"]["months"]) < 48
        assert b["summary"]["cash_low"] == cash_low(o.run)


# --- G6: choose the balances -------------------------------------------------------------------------------

def test_balances_subset_keeps_months_and_only_the_chosen_keys(default_result):
    res = scenario_result(student_profile(), small_request(balances=["net_worth", "cash"]))
    for b, full in zip(res["branches"], default_result["branches"], strict=True):
        assert list(b["series"]) == ["months", "cash", "net_worth"]  # canonical order, not request order
        assert b["series"]["cash"] == full["series"]["cash"] and b["series"]["months"] == full["series"]["months"]
        assert b["summary"] == full["summary"]  # summaries do not depend on the choice
    assert [e.message for e in Draft202012Validator(SCHEMA).iter_errors(res)] == []


def test_default_series_has_all_five_balances(default_result):
    assert list(default_result["branches"][0]["series"]) == ["months", "cash", "investments", "debt", "net_worth",
                                                              "liquid"]


@pytest.mark.parametrize("balances", [[], ["cash", "cash"], ["bonds"]])
def test_invalid_balances_are_rejected(balances):
    profile = student_profile()
    with pytest.raises(RequestError):
        parse_request(make_request(profile, options={"balances": balances}), profile)
