"""Plan 04 §9: a frozen salary reduces variance; the probability range is ordered; identical runs are computed once."""

from __future__ import annotations

import copy

import numpy as np
import pytest
from engine_helpers import employed_profile, event, make_request, node

from fintwin.analysis.assemble import scenario_result
from fintwin.analysis.breakdown import uncertainty_breakdown
from fintwin.analysis.history import projected_profile
from fintwin.analysis.runs import AnalysisRuns
from fintwin.analysis.voi import Z_QUARTILE, first_unknown_salary, gross_salary_at_start, value_of_information
from fintwin.engine.run import run_request


def job_request(profile, known=None, **params):
    p = {"occupation_id": "software_developer", "city_id": "zurich", **params}
    if known:
        p["known_gross_annual_salary_chf"] = known
    tree = node("root", [], [node("a", [event("j", "start_job", 3, **p)])])
    return make_request(profile, tree, n_paths=400, horizon=48)


def goal_profile():
    """Employed profile with a goal in the middle of the outcome range (probabilities away from 0 and 1)."""
    profile = employed_profile(cash=2_000.0)
    goal = copy.deepcopy(profile.goals[0])
    goal.target_chf, goal.target_month = 200_000.0, "2030-06"
    profile.goals[:] = [goal]
    return profile


def test_known_salary_item_reduces_sd_and_orders_the_range():
    profile = goal_profile()
    res = scenario_result(profile, job_request(profile), analysis_n_paths=600)
    branch = next(b for b in res["branches"] if b["branch_id"] == "root/a")
    item = next(v for v in branch["value_of_information"] if v["id"] == "known_salary:j")
    assert 0 < item["sd_reduction_chf"] <= branch["uncertainty_breakdown"]["total_sd_chf"]
    rng = item["goal_probability_ranges"][0]
    assert rng["low_case_salary_chf"] < rng["high_case_salary_chf"]
    assert rng["low_case_probability"] < rng["high_case_probability"]
    assert "CHF of 2027-01" in item["description"]
    assert [v["id"] for v in branch["value_of_information"]][-1] == "more_history_6m"


def test_known_salary_leaves_only_the_history_item():
    profile = employed_profile()
    res = scenario_result(profile, job_request(profile, known=90_000), analysis_n_paths=300)
    for b in res["branches"]:
        assert [v["id"] for v in b["value_of_information"]] == ["more_history_6m"]
        assert all(s["group"] != "salary" for s in b["uncertainty_breakdown"]["sources"])


def test_gross_salary_percentiles():
    profile = employed_profile()
    out = run_request(job_request(profile), profile)
    item = first_unknown_salary(out.by_id("root/a"))
    low, mid, high = (gross_salary_at_start(item, z) for z in (-Z_QUARTILE, 0.0, Z_QUARTILE))
    assert 40_000 < low < mid < high


def test_identical_runs_are_computed_once():
    profile = employed_profile()
    out = run_request(job_request(profile), profile)
    runs = AnalysisRuns(profile, out, 250)  # differs from the headline size: every re-run is a simulation
    outcome = out.by_id("root/a")
    uncertainty_breakdown(outcome, runs)  # full + habits + salary + macro + shocks
    assert runs.simulations == 5
    value_of_information(profile, outcome, runs)  # + z=-0.674, z=+0.674, projected; z=0 equals the salary freeze
    assert runs.simulations == 8
    value_of_information(profile, outcome, runs)
    assert runs.simulations == 8


def test_headline_run_is_reused_when_it_has_the_analysis_size():
    profile = employed_profile()
    out = run_request(job_request(profile), profile)
    runs = AnalysisRuns(profile, out, out.request.n_paths)
    outcome = out.by_id("root/a")
    assert runs.run(outcome) is outcome.run and runs.simulations == 0


def test_canonical_form_of_salary_freezes():
    c = AnalysisRuns.canonical
    assert c(["job1"], ["salary:job1"], None) == c(["job1"], ["salary"], None) == c(["job1"], [], {"job1": 0.0})
    assert c(["job1", "job2"], ["salary:job1"], None) != c(["job1", "job2"], ["salary"], None)
    assert c(["job1"], ["salary"], {"job1": 0.5})[1] == (("job1", 0.5),)


def test_more_history_shrinks_the_spread():
    profile = employed_profile()
    proj = projected_profile(profile, 6)
    for a, b in zip(profile.categories, proj.categories, strict=True):
        if a.stream is not None:
            assert b.stream.posterior.kappa == a.stream.posterior.kappa + 6
            assert b.stream.posterior.mu == a.stream.posterior.mu and b.stream.mean_chf == a.stream.mean_chf
    out = run_request(make_request(profile, node("root", [], []), n_paths=2000), profile)
    runs = AnalysisRuns(profile, out, 2000)
    sd_full = np.std(runs.run(out.baseline).net_worth[:, -1])
    sd_proj = np.std(runs.run(out.baseline, projected=True).net_worth[:, -1])
    assert sd_proj < sd_full


def test_goals_the_salary_does_not_move_are_left_out_of_the_ranges():
    profile = goal_profile()
    profile.goals[0].target_chf = 1.0  # reached in every future, whatever the salary
    res = scenario_result(profile, job_request(profile), analysis_n_paths=300)
    item = next(v for b in res["branches"] for v in b["value_of_information"] if v["id"] == "known_salary:j")
    assert item["goal_probability_ranges"] == []


def test_salary_chf_values_are_the_simulated_gross_at_the_quartiles_in_start_month_prices():
    """``low_case_salary_chf`` / ``high_case_salary_chf`` equal the gross the simulation uses at z = -/+0.674,
    deflated by the wage index to the prices of the request's start month."""
    from fintwin.engine.config import load_engine_config
    from fintwin.engine.params import draw_params
    from fintwin.engine.step import Simulator
    from fintwin.engine.streams import StreamFactory

    profile = goal_profile()
    out = run_request(job_request(profile), profile)
    outcome = out.by_id("root/a")
    item = value_of_information(profile, outcome, AnalysisRuns(profile, out, 300))[0]
    assert item["id"] == "known_salary:j" and item["goal_probability_ranges"]
    rng = item["goal_probability_ranges"][0]
    salary = first_unknown_salary(outcome)
    timeline, t = outcome.timeline, salary.salary.start_t
    for z, key in ((-Z_QUARTILE, "low_case_salary_chf"), (Z_QUARTILE, "high_case_salary_chf")):
        factory = StreamFactory(out.request.seed, 50)
        params = draw_params(profile, timeline, factory, frozenset(), {salary.salary.slot: z},
                             float(load_engine_config()["size_cap_z"]))
        sim = Simulator(profile, timeline, factory, params, frozenset(), False)
        gross = sim.salary_gross(salary, t) / sim.W[:, t] * sim.W[:, 0]  # nominal gross deflated to start month
        assert np.allclose(gross, gross[0])
        assert rng[key] == pytest.approx(float(gross[0]), abs=0.01)
    assert rng["low_case_salary_chf"] < rng["high_case_salary_chf"]
