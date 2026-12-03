"""Plan 04 §9: on a toy model with known additive variances the shares are within 2 % of the truth."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from fintwin.analysis.breakdown import breakdown_from_variances, present_groups, uncertainty_breakdown

SDS = {"habits": 3.0, "salary": 6.0, "macro": 2.0, "shocks": 4.0}


def toy_outcome(with_salary=True):
    salary = SimpleNamespace(kind="salary", salary=SimpleNamespace(known=False))
    return SimpleNamespace(timeline=SimpleNamespace(items={"s": salary} if with_salary else {}))


def toy_run_fn(sds, n=200_000):
    """Y = sum of independent Normal(0, sd_g); freezing g removes its term (same draws otherwise)."""
    rng = np.random.default_rng(7)
    z = {g: rng.standard_normal(n) for g in sds}

    def run_fn(outcome, freeze=()):
        y = sum(sd * z[g] for g, sd in sds.items() if g not in freeze)
        return SimpleNamespace(net_worth=np.asarray(y)[:, None])

    return run_fn


def test_shares_match_true_variance_shares():
    bd = uncertainty_breakdown(toy_outcome(), toy_run_fn(SDS))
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
