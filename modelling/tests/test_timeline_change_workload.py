"""``change_workload`` (plan 03 §4.6): gross × new/old workload, net pay recomputed through the normal path."""

from __future__ import annotations

import numpy as np
import pytest
from engine_helpers import codes, compile_tree, employed_profile, event, make_request, node, student_profile

from fintwin.engine.errors import RequestError
from fintwin.engine.run import run_request


def expected_values(out, branch_id, item_id):
    return next(li.values for li in out.by_id(branch_id).expected.line_items if li.item_id == item_id)


def test_new_job_workload_array_is_scaled_from_the_start_month():
    profile = employed_profile()
    tree = node("root", [event("j", "start_job", 3, occupation_id="cook", workload_pct=100),
                         event("w", "change_workload", 12, workload_pct=50)])
    tl = compile_tree(profile, tree, horizon=60)[0]
    spec = tl.items["salary:j"].salary
    assert spec.workload[3] == 1.0 and spec.workload[11] == 1.0
    assert spec.workload[12] == pytest.approx(0.5) and spec.workload[59] == pytest.approx(0.5)
    assert tl.contexts[12].workload_pct == 50 and tl.contexts[11].workload_pct == 100
    seg = [s for s in tl.items["salary:j"].trace_segments() if s.from_t <= 12 < s.to_t][0]
    assert "workload change" in seg.formula
    assert [(i.name, i.value, i.origin) for i in seg.inputs
            if i.name in ("current workload", "new workload")] == [
        ("current workload", 100.0, "user"), ("new workload", 50.0, "user")]


def test_known_offer_is_scaled_by_new_over_old_workload():
    profile = employed_profile()
    tree = node("root", [event("j", "start_job", 0, occupation_id="cook", known_gross_annual_salary_chf=90_000),
                         event("w", "change_workload", 6, workload_pct=60)])
    tl = compile_tree(profile, tree, horizon=24)[0]
    assert tl.items["salary:j"].salary.workload[6] == pytest.approx(0.6)


def test_current_job_net_pay_is_recomputed_not_just_scaled():
    profile = employed_profile(income=9000.0, cash=50_000.0)
    tree = node("root", [], [node("part", [event("w", "change_workload", 12, workload_pct=80)])])
    out = run_request(make_request(profile, tree, horizon=36, n_paths=200), profile)
    base = expected_values(out, "baseline", "income_main")
    part = expected_values(out, "root/part", "income_main")
    assert np.array_equal(base[:12], part[:12])
    ratio = part[12:] / base[12:]
    assert ratio.min() > 0.80 and ratio.max() < 0.88  # progressive tax: net falls by less than gross
    seg = [s for s in out.by_id("root/part").expected.line_items[0].segments] + [
        s for li in out.by_id("root/part").expected.line_items if li.item_id == "income_main" for s in li.segments]
    assert any("net pay at the new workload" in s.formula for s in seg)


def test_job_loss_benefit_uses_the_reduced_salary():
    profile = employed_profile(income=9000.0)
    tree = node("root", [], [node("part", [event("w", "change_workload", 0, workload_pct=50)])])
    out = run_request(make_request(profile, tree, horizon=24, n_paths=1500), profile)
    benefit = lambda b: out.by_id(b).run.item_means[out.by_id(b).run.item_ids.index("benefit:current")].sum()  # noqa: E731
    assert benefit("root/part") < 0.7 * benefit("baseline")


def test_self_employed_income_is_scaled_directly():
    profile = employed_profile(status="self_employed")
    tree = node("root", [event("w", "change_workload", 4, workload_pct=50)])
    tl = compile_tree(profile, tree, horizon=24)[0]
    assert tl.items["income_main"].mult[3] == 1.0 and tl.items["income_main"].mult[4] == pytest.approx(0.5)
    assert not tl.groups


def test_without_a_job_nothing_changes_and_a_warning_says_so():
    profile = student_profile()
    tree = node("root", [event("w", "change_workload", 4, workload_pct=50)])
    tl = compile_tree(profile, tree, horizon=24)[0]
    assert "NO_ACTIVE_JOB" in codes(tl)
    assert (tl.items["income_main"].mult == 1.0).all()


@pytest.mark.parametrize("pct, fragment", [(5, "at least 10"), (101, "at most 100"), (50.5, "whole number")])
def test_invalid_workload_is_a_request_error(pct, fragment):
    profile = employed_profile()
    with pytest.raises(RequestError, match=fragment) as err:
        compile_tree(profile, node("root", [event("w", "change_workload", 2, workload_pct=pct)]))
    assert err.value.code == "INVALID_PARAMS"
