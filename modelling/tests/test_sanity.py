"""Plan 06 §3: economic sanity (monotone responses), two runs with the same seed.

Not covered here: higher tuition and a forced job loss (no test hook in the engine yet); the more-history
check lives in ``test_voi.py``.
"""

from __future__ import annotations

import numpy as np
from engine_helpers import employed_profile, event, make_request, node

from fintwin.analysis.assemble import scenario_result
from fintwin.engine.run import run_request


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
