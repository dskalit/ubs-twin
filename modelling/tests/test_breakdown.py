"""Plan 04 §9: on a toy model with known additive variances the shares are within 2 % of the truth."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from fintwin.analysis.noise import bootstrap_indices
from fintwin.analysis.breakdown import breakdown_from_variances, present_groups, uncertainty_breakdown

SDS = {"habits": 3.0, "salary": 6.0, "macro": 2.0, "shocks": 4.0}


def toy_outcome(with_salary=True):
    salary = SimpleNamespace(kind="salary", salary=SimpleNamespace(known=False))
    return SimpleNamespace(timeline=SimpleNamespace(items={"s": salary} if with_salary else {}))


def toy_runs(sds, n=40_000):
    """Y = sum of independent Normal(0, sd_g); freezing g removes its term (same draws otherwise)."""
    rng = np.random.default_rng(7)
    z = {g: rng.standard_normal(n) for g in sds}

    def run(outcome, freeze=()):
        y = sum(sd * z[g] for g, sd in sds.items() if g not in freeze)
        return SimpleNamespace(net_worth=np.asarray(y)[:, None])

    return SimpleNamespace(run=run, bootstrap_idx=bootstrap_indices(0, n, 50))


def test_shares_match_true_variance_shares():
    bd = uncertainty_breakdown(toy_outcome(), toy_runs(SDS))
    total = sum(v**2 for v in SDS.values())
    for s in bd.sources:
        assert s.share == pytest.approx(SDS[s.group] ** 2 / total, abs=0.02)
    assert sum(s.share for s in bd.sources) == pytest.approx(1.0)
    assert abs(bd.interaction_share) < 0.02
    assert bd.total_sd_chf == pytest.approx(total**0.5, rel=0.01)
    assert bd.sources[0].group == "salary"  # largest first


def test_sd_reduction_is_sd_difference():
    bd = breakdown_from_variances(100.0, {"habits": 64.0, "shocks": 100.0})
    by = {s.group: s for s in bd.sources}
    assert by["habits"].sd_reduction_chf == pytest.approx(10 - 8)
    assert by["habits"].share == 1.0 and by["shocks"].share == 0.0 and by["shocks"].sd_reduction_chf == 0.0
    assert bd.interaction_share == pytest.approx(1 - 36 / 100)


def test_groups_absent_from_the_branch_are_skipped():
    assert present_groups(toy_outcome(with_salary=False)) == ["habits", "macro", "shocks"]
    known = SimpleNamespace(kind="salary", salary=SimpleNamespace(known=True))
    assert "salary" not in present_groups(SimpleNamespace(timeline=SimpleNamespace(items={"s": known})))


def test_degenerate_variance():
    bd = breakdown_from_variances(0.0, {"habits": 0.0})
    assert bd.sources[0].share == 0.0 and bd.interaction_share == 0.0 and bd.top is None


def test_negative_interaction_when_reductions_exceed_total():
    bd = breakdown_from_variances(100.0, {"habits": 20.0, "shocks": 30.0})  # reductions 80 + 70 > 100
    assert bd.interaction_share < 0


def test_reductions_within_noise_count_as_zero():
    sds = {"habits": 0.05, "salary": 10.0, "macro": 0.05, "shocks": 4.0}  # habits and macro are noise
    bd = uncertainty_breakdown(toy_outcome(), toy_runs(sds, 2_000))
    by = {s.group: s for s in bd.sources}
    assert by["habits"].share == 0.0 and by["habits"].sd_reduction_chf == 0.0
    assert by["macro"].share == 0.0 and by["macro"].sd_reduction_chf == 0.0
    assert by["salary"].share > 0.8 and sum(s.share for s in bd.sources) == pytest.approx(1.0)


def test_real_freezing_on_the_engine():
    """The breakdown on real simulations (no mocked run function): each frozen group lowers the spread, the
    salary dominates a job with unknown pay, and the shares add up."""
    from engine_helpers import employed_profile, event, make_request, node

    from fintwin.analysis.runs import AnalysisRuns
    from fintwin.engine.run import run_request

    profile = employed_profile()
    tree = node("root", [], [node("a", [event("j", "start_job", 2, occupation_id="software_developer",
                                              city_id="zurich")])])
    out = run_request(make_request(profile, tree, n_paths=400, horizon=48), profile)
    runs = AnalysisRuns(profile, out, 800)
    outcome = out.by_id("root/a")
    bd = uncertainty_breakdown(outcome, runs)
    sd = lambda run: float(np.std(run.net_worth[:, -1], ddof=1))  # noqa: E731
    full = runs.run(outcome)
    assert bd.total_sd_chf == pytest.approx(sd(full))
    assert {s.group for s in bd.sources} == {"habits", "salary", "macro", "shocks"}
    for g in ("habits", "salary", "macro", "shocks"):
        assert sd(runs.run(outcome, freeze=(g,))) < sd(full) * 1.02
    assert bd.sources[0].group == "salary" and bd.sources[0].share > 0.5
    assert sum(s.share for s in bd.sources) == pytest.approx(1.0)
    assert sd(runs.run(outcome, freeze=("salary",))) < 0.6 * sd(full)  # real draws were replaced by z = 0
