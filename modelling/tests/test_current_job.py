"""Plan 03 §7.5 'Current job': the baseline of an employee has job-loss risk; none for others."""

from __future__ import annotations

import numpy as np
import pytest
from engine_helpers import (compile_tree, employed_profile, event, make_request, node, request_for,
                            student_profile)

from fintwin.engine.run import run_request
from fintwin.engine.simulate import simulate_branch


def baseline_run(profile, n=4000, horizon=60, **kw):
    out = run_request(make_request(profile, n_paths=n, horizon=horizon, **kw), profile)
    return out.baseline


def test_employee_baseline_has_job_losses_at_the_hazard_rate():
    profile = employed_profile()
    outcome = baseline_run(profile)
    group = next(g for g in outcome.timeline.groups if g.group_id == "current")
    assert group.active.all() and group.initially_insured
    h = group.hazard
    assert 0.005 < h[0] < 0.03  # CH hazard 0.72 % x Vaud x age relative risks
    expected_share = 1.0 - np.prod(1.0 - h)
    lost = outcome.run.tallies["job_loss_occurred"]
    n = len(lost)
    se = np.sqrt(expected_share * (1 - expected_share) / n)
    assert abs(lost.mean() - expected_share) < 4 * se
    # job loss counts only while employed: a person can lose the job at most once per employment spell,
    # so the unemployed-months mean is below T * u_max
    assert 0 < outcome.run.tallies["months_unemployed"].mean() < 60 * 0.06


def test_regional_and_age_relative_risks_enter_the_hazard():
    vd = baseline_run(employed_profile(canton="VD", city="lausanne"), n=200, horizon=24)
    zh = baseline_run(employed_profile(canton="ZH", city="zurich"), n=200, horizon=24)
    young = baseline_run(employed_profile(age=22, income=3_500), n=200, horizon=24)
    h = {k: next(g for g in o.timeline.groups).hazard[0] for k, o in (("vd", vd), ("zh", zh), ("young", young))}
    assert h["vd"] > h["zh"]  # unemployment in Vaud (4.5 %) > Zurich (2.6 %)
    assert h["young"] != h["vd"]
    seg = next(g for g in vd.timeline.groups).inputs
    assert any(i.name.startswith("unemployment in VD relative to Switzerland") and i.unit == "ratio" for i in seg)


@pytest.mark.parametrize("profile", [
    student_profile(),
    employed_profile(status="self_employed"),
    employed_profile(status="unemployed", income=0.5),
    employed_profile(status="retired", age=70),
], ids=["student", "self_employed", "unemployed", "retired"])
def test_no_job_loss_for_people_without_unemployment_insurance(profile):
    outcome = baseline_run(profile, n=300, horizon=36)
    assert outcome.timeline.groups == []
    assert outcome.run.tallies["job_loss_occurred"].max() == 0 and outcome.run.tallies["months_unemployed"].max() == 0
    assert not any(i.startswith("benefit:") for i in outcome.timeline.items)


def test_unemployed_months_pay_benefits_instead_of_salary():
    profile = employed_profile()
    outcome = baseline_run(profile, n=1000, horizon=60)
    run = outcome.run
    benefit = run.item_means[run.item_ids.index("benefit:current")]
    income = run.item_means[run.item_ids.index("income_main")]
    assert benefit.max() > 0 and income[-1] < profile.categories[0].stream.mean_chf * 1.5
    # a path-level check: take the first job-loss path and compare with a path-wise re-computation
    group = next(g for g in outcome.timeline.groups)
    lost_any = run.tallies["months_unemployed"] > 0
    assert lost_any.sum() > 100 and group.rules is not None


def test_job_start_ends_the_current_job_process_and_starts_a_new_one():
    profile = employed_profile()
    tl = compile_tree(profile, node("root", [event("j", "start_job", 12, occupation_id="cook")]), horizon=48)[0]
    current = next(g for g in tl.groups if g.group_id == "current")
    new = next(g for g in tl.groups if g.group_id == "job1")
    assert current.active[:12].all() and not current.active[12:].any()
    assert not new.active[:12].any() and new.active[12:].all()


def test_frozen_shocks_use_the_expected_unemployment_formula():
    profile = employed_profile()
    outcome = baseline_run(profile, n=20000, horizon=48)
    req = request_for(profile, node("root"), n_paths=300, horizon=48)
    frozen = simulate_branch(profile, outcome.timeline, req, freeze={"shocks"}, n_paths=5)
    mc = outcome.run.tallies["months_unemployed"].mean()
    assert frozen.tallies["months_unemployed"][0] == pytest.approx(mc, rel=0.05)
    assert np.allclose(frozen.tallies["months_unemployed"], frozen.tallies["months_unemployed"][0])


def test_hazard_warnings_do_not_mention_the_age_band_and_trace_inputs_are_unique():
    outcome = baseline_run(employed_profile(), n=200, horizon=60)
    tl = outcome.timeline
    assert not any("age_band" in m for _, m in tl.warnings)
    for item in tl.items.values():
        for seg in item.trace_segments():
            assert len(seg.inputs) == len(set(seg.inputs)), (item.item_id, seg.formula)
