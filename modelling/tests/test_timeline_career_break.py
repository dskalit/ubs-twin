"""``career_break`` (plan 03 §4.6): no job income, ``not_working``, job loss off; the job resumes unchanged."""

from __future__ import annotations

import numpy as np
import pytest
from engine_helpers import codes, compile_tree, employed_profile, event, make_request, node, student_profile

from fintwin.engine.run import run_request


def test_current_job_is_paused_for_exactly_the_break():
    profile = employed_profile()
    tl = compile_tree(profile, node("root", [event("b", "career_break", 6, duration_months=12)]), horizon=48)[0]
    inc = tl.items["income_main"]
    assert inc.active[:6].all() and not inc.active[6:18].any() and inc.active[18:].all()
    assert {tl.contexts[t].employment_mode for t in range(6, 18)} == {"not_working"}
    assert tl.contexts[5].employment_mode == tl.contexts[18].employment_mode == "employed"
    current = next(g for g in tl.groups if g.group_id == "current")
    assert not current.active[6:18].any() and current.active[18:].all() and current.hazard[6:18].max() == 0
    assert [(e.event_id, e.start_t, e.end_t) for e in tl.events] == [("b", 6, 18)]
    assert any("Career break" in m for m in tl.messages)


def test_break_longer_than_the_horizon_is_cut():
    profile = employed_profile()
    tl = compile_tree(profile, node("root", [event("b", "career_break", 20, duration_months=36)]), horizon=24)[0]
    assert tl.items["income_main"].active[:20].all() and not tl.items["income_main"].active[20:].any()


def test_new_job_resumes_at_the_same_salary_position_with_the_same_draws():
    profile = employed_profile()
    tree = node("root", [event("j", "start_job", 0, occupation_id="software_developer")], [
        node("plain", []), node("pause", [event("b", "career_break", 12, duration_months=12)])])
    out = run_request(make_request(profile, tree, horizon=60, n_paths=300), profile)
    plain, pause = out.by_id("root/plain"), out.by_id("root/pause")
    assert np.array_equal(plain.run.tallies["salary_z:job1"], pause.run.tallies["salary_z:job1"])
    a, b = (next(li.values for li in o.expected.line_items if li.item_id == "salary:j") for o in (plain, pause))
    assert np.array_equal(a[:12], b[:12]) and (b[12:24] == 0).all()
    # same salary position afterwards (the wage index runs through the break); the expected share of unemployed
    # months starts again after the break, so the expected pay is higher at first and converges to the plain job
    assert b[24] > a[24] and b[-1] == pytest.approx(a[-1], rel=0.01)
    assert pause.run.cash[:, 30].mean() < plain.run.cash[:, 30].mean()


def test_no_job_loss_and_no_benefit_during_the_break():
    profile = employed_profile()
    tree = node("root", [], [node("pause", [event("b", "career_break", 0, duration_months=24)])])
    out = run_request(make_request(profile, tree, horizon=24, n_paths=800), profile)
    run = out.by_id("root/pause").run
    assert run.tallies["months_unemployed"].max() == 0 and run.tallies["job_loss_occurred"].max() == 0
    assert out.baseline.run.tallies["months_unemployed"].max() > 0  # the baseline does carry the risk
    assert "benefit:current" not in out.by_id("root/pause").timeline.items or \
        run.item_means[run.item_ids.index("benefit:current")].max() == 0


def test_a_job_started_during_the_break_does_not_resurrect_the_old_one():
    profile = employed_profile()
    tree = node("root", [event("b", "career_break", 6, duration_months=12),
                         event("j", "start_job", 10, occupation_id="cook")])
    tl = compile_tree(profile, tree, horizon=48)[0]
    assert not tl.items["income_main"].active[6:].any()
    assert tl.items["salary:j"].active[10:].all()
    assert tl.contexts[10].employment_mode == "employed" and tl.contexts[20].employment_mode == "employed"


def test_without_a_job_a_warning_and_no_change():
    profile = student_profile()
    tl = compile_tree(profile, node("root", [event("b", "career_break", 3, duration_months=6)]), horizon=24)[0]
    assert "NO_ACTIVE_JOB" in codes(tl)
    assert tl.items["income_main"].active.all() and tl.contexts[4].employment_mode == "student"
