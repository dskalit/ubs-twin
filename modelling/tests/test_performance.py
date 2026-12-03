"""Plan 03 §13: speed budget (marked slow)."""

from __future__ import annotations

import time

import pytest
from engine_helpers import EXAMPLE_REQUEST, employed_profile, event, node, request_for

from fintwin.engine.request import enumerate_branches
from fintwin.engine.run import run_request
from fintwin.engine.simulate import simulate_branch
from fintwin.engine.timeline import compile_branch

pytestmark = pytest.mark.slow


def test_one_branch_2000_paths_120_months_under_half_a_second():
    profile = employed_profile(saving=200.0, buffer=1_000.0)
    tree = node("root", [], [node("a", [event("j", "start_job", 6, occupation_id="software_developer",
                                              city_id="zurich"),
                                        event("x", "one_off", 30, label="x", amount_chf=3_000)])])
    request = request_for(profile, tree, n_paths=2000, horizon=120)
    branch = enumerate_branches(request)[1]
    simulate_branch(profile, compile_branch(profile, branch, request), request)  # warm caches
    t0 = time.perf_counter()
    timeline = compile_branch(profile, branch, request)
    run = simulate_branch(profile, timeline, request)
    elapsed = time.perf_counter() - t0
    assert run.cash.shape == (2000, 120)
    assert elapsed < 0.5, f"{elapsed:.2f}s"


def test_example_request_with_four_branches_is_fast():
    from engine_helpers import student_profile
    t0 = time.perf_counter()
    out = run_request(dict(EXAMPLE_REQUEST, n_paths=2000, horizon_months=120), student_profile())
    assert time.perf_counter() - t0 < 3.0
    assert len(out.outcomes) == 4


def test_nine_branches_under_four_seconds():
    profile = employed_profile()
    kids = [node(f"c{i}", [event(f"e{i}", "one_off", 3 + i, label="x", amount_chf=500.0 * (i + 1))])
            for i in range(8)]
    request_doc_tree = node("root", [], kids)
    t0 = time.perf_counter()
    out = run_request(__import__("engine_helpers").make_request(profile, request_doc_tree, n_paths=2000, horizon=120),
                      profile)
    assert time.perf_counter() - t0 < 4.0
    assert len(out.outcomes) == 9


def test_analysis_example_request_timing():
    """Plan 03 §10 with all analysis re-runs: 3 branches < 10 s, 9 branches < 25 s (example request: 3 branches
    plus the baseline)."""
    from engine_helpers import student_profile

    from fintwin.analysis.assemble import scenario_result
    t0 = time.perf_counter()
    scenario_result(student_profile(), dict(EXAMPLE_REQUEST, n_paths=2000, horizon_months=120))
    assert time.perf_counter() - t0 < 10.0


def test_analysis_nine_branches_under_25_seconds():
    from engine_helpers import make_request

    from fintwin.analysis.assemble import scenario_result
    profile = employed_profile()
    kids = [node(f"c{i}", [event(f"e{i}", "start_job", 3 + i, occupation_id="software_developer", city_id="zurich")])
            for i in range(8)]
    t0 = time.perf_counter()
    res = scenario_result(profile, make_request(profile, node("root", [], kids), n_paths=2000, horizon=120))
    assert time.perf_counter() - t0 < 25.0
    assert len(res["branches"]) == 9
