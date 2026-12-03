"""Plan 06 §3: economic sanity (monotone responses), two runs with the same seed.

Covered: salary, rent, tuition, forced job loss, known vs unknown salary, more history. The engine has no
public job-loss hook, so the forced job loss monkeypatches the monthly hazard (``employment._hazard_for``)
to a high value; the model code is not changed.
"""

from __future__ import annotations

import numpy as np
from engine_helpers import compile_tree, employed_profile, event, make_request, node

from fintwin.analysis.assemble import scenario_result
from fintwin.engine import employment
from fintwin.engine.run import run_request
from fintwin.engine.simulate import simulate_branch


def job_tree(**params):
    return node("root", [], [node("a", [event("j", "start_job", 2, occupation_id="software_developer",
                                              city_id="zurich", **params)])])


def run_job(profile, **params):
    return run_request(make_request(profile, job_tree(**params), n_paths=600, horizon=36), profile).by_id("root/a")


def test_higher_known_salary_gives_higher_net_worth_and_goal_probability():
    profile = employed_profile(cash=2_000.0)
    low = run_job(profile, known_gross_annual_salary_chf=80_000)
    high = run_job(profile, known_gross_annual_salary_chf=120_000)
    assert np.median(high.run.net_worth[:, -1]) > np.median(low.run.net_worth[:, -1])
    assert (high.run.liquid[:, -1] >= 20_000).mean() >= (low.run.liquid[:, -1] >= 20_000).mean()


def test_known_salary_has_lower_variance_than_unknown():
    profile = employed_profile()
    unknown = run_job(profile)
    known = run_job(profile, known_gross_annual_salary_chf=100_000)
    assert np.var(known.run.net_worth[:, -1]) < np.var(unknown.run.net_worth[:, -1])


def test_move_to_a_dearer_city_raises_rent_line():
    profile = employed_profile()
    rent = {}
    for city in ("zurich", "bern"):
        tree = node("root", [], [node("a", [event("m", "move", 3, city_id=city)])])
        out = run_request(make_request(profile, tree, n_paths=200, horizon=24), profile)
        rent[city] = {li.item_id: li for li in out.by_id("root/a").expected.line_items}["rent"].values[-1]
    assert rent["zurich"] > rent["bern"]


def test_goal_probability_never_falls_when_salary_is_higher_in_the_result():
    profile = employed_profile(cash=2_000.0)
    req = make_request(profile, node("root", [], [
        node("lo", [event("a", "start_job", 2, occupation_id="software_developer", city_id="zurich",
                          known_gross_annual_salary_chf=70_000)]),
        node("hi", [event("b", "start_job", 2, occupation_id="software_developer", city_id="zurich",
                          known_gross_annual_salary_chf=130_000)])]), n_paths=300, horizon=36)
    res = scenario_result(profile, req, analysis_n_paths=300)
    by = {b["branch_id"]: b for b in res["branches"]}
    assert by["root/hi"]["summary"]["net_worth_end"]["p50"] > by["root/lo"]["summary"]["net_worth_end"]["p50"]
    assert by["root/hi"]["summary"]["delta_vs_baseline"]["net_worth_end_median_difference"] > \
        by["root/lo"]["summary"]["delta_vs_baseline"]["net_worth_end_median_difference"]


def studies_tree(**params):
    return node("root", [], [node("a", [event("s", "start_studies", 3, institution_id="eth_zurich", level="master",
                                              field_id="engineering", duration_semesters=4,
                                              side_income_mode="none", relocate=False, **params)])])


def test_higher_tuition_lowers_net_worth_and_raises_the_tuition_line():
    profile = employed_profile(cash=30_000.0)
    out = {}
    for origin in ("resident", "foreign"):  # ETH fee per semester: CHF 730 vs CHF 2,190 (reference data)
        run = run_request(make_request(profile, studies_tree(student_origin=origin), n_paths=600, horizon=36),
                          profile).by_id("root/a")
        items = {li.item_id: li for li in run.expected.line_items}
        out[origin] = (np.median(run.run.net_worth[:, -1]), max(items["tuition:s"].values))
    assert out["foreign"][1] > out["resident"][1]
    assert out["foreign"][0] < out["resident"][0]


def test_forced_job_loss_lowers_net_worth(monkeypatch):
    profile = employed_profile(cash=5_000.0)

    def end_net_worth(hazard: float):
        monkeypatch.setattr(employment, "_hazard_for", lambda *a, **k: (hazard, []))
        timeline, request = compile_tree(profile, node("root", [], []), 0, n_paths=600, horizon=36)
        run = simulate_branch(profile, timeline, request)
        return np.median(run.net_worth[:, -1]), run.tallies["months_unemployed"].mean()

    none, none_months = end_net_worth(0.0)
    forced, forced_months = end_net_worth(0.5)  # almost everybody loses the job within a few months
    assert none_months == 0 and forced_months > 6
    assert forced < none


def test_more_history_shrinks_habit_uncertainty_on_a_real_profile():
    """Same person with 6 vs 24 months of history; only the habits (profile streams) are uncertain."""
    from fintwin.profile import build_profile

    spread = {}
    for label, end in (("short", "2025-06"), ("long", None)):
        profile = build_profile("P01200", history_end_month=end)
        timeline, request = compile_tree(profile, node("root", [], []), 0, n_paths=2000, horizon=24)
        run = simulate_branch(profile, timeline, request, freeze=["salary", "macro", "shocks"])
        spread[label] = (profile.history.months_used, float(np.var(run.net_worth[:, -1])))
    assert spread["short"][0] < spread["long"][0]
    assert spread["long"][1] < spread["short"][1]
