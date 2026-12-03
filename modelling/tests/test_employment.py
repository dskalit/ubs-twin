"""Plan 03 §7.5: eligibility, benefit caps, expected-unemployment formula vs. Monte Carlo."""

from __future__ import annotations

import numpy as np
import pytest

from fintwin.engine.employment import EmploymentRuntime, expected_unemployment_share, labour_band
from fintwin.engine.items import BenefitRules, JobGroup
from fintwin.engine.netpay import build_netpay
from fintwin.engine.refs import Refs
from fintwin.engine.streams import MonthlyStream

T = 60
RULES = BenefitRules(
    replacement_standard=0.7, replacement_dependants=0.8, low_income_threshold_monthly=3797.5,
    min_contribution_months=12, framework_months=24, contribution_months_standard=18, max_months_standard=18.4332,
    max_months_short=11.9816, max_months_under_25=9.2166, alv_ceiling=148_200.0)


def make_group(hazard, *, age=35, children=0, mean_duration=4.0, active=None) -> JobGroup:
    pay = build_netpay(Refs(), "ZH", "single", age, "2027-03", "2027-01")
    hz = np.broadcast_to(np.asarray(hazard, dtype=float), (T,)).copy()
    return JobGroup(
        group_id="current", active=np.ones(T, dtype=bool) if active is None else active, hazard=hz,
        mean_duration=mean_duration, income_items=["income_main"], netpays=[pay], netpay_idx=np.zeros(T, dtype=int),
        age=np.full(T, age), children=np.full(T, children), rules=RULES, base_item="income_main")


def runtime(group, n, *, insured, frozen=False, seed=1):
    return EmploymentRuntime([group], T, n, lambda name: MonthlyStream(seed, name, n), frozen=frozen, enabled=True,
                             initial_insured=insured, framework_months=24)


def run_months(rt, group, n, months=T, gross=96_000.0):
    paid, weights = [], []
    for t in range(months):
        out = rt.month(t, {"current": np.full(n, gross)}, np.ones(n))
        paid.append(out["current"].benefit.copy())
        weights.append(out["current"].weight.copy())
    return np.array(paid), np.array(weights)


def test_labour_band():
    bands = [[15, 24, "15-24"], [25, 49, "25-49"], [50, 64, "50-64"]]
    assert [labour_band(a, bands) for a in (18, 24, 25, 49, 50, 64, 65)] == [
        "15-24", "15-24", "25-49", "25-49", "50-64", "50-64", "all"]


@pytest.mark.parametrize("loss_month, eligible", [(10, False), (11, True), (12, True)])
def test_eligibility_needs_the_minimum_contribution_months(loss_month, eligible):
    """Loss at the end of month ``m``: ``m + 1`` insured months. 11 -> not eligible, 12 -> eligible."""
    hazard = np.zeros(T)
    hazard[loss_month] = 1.0
    group = make_group(hazard, mean_duration=1000.0)
    rt = runtime(group, 1, insured=False)
    paid, weights = run_months(rt, group, 1)
    assert weights[loss_month, 0] == 1.0 and weights[loss_month + 1, 0] == 0.0  # unemployed from the next month
    assert bool(paid[loss_month + 1, 0] > 0) is eligible


@pytest.mark.parametrize("age, insured_months, expected_paid", [
    (35, 24, 19),   # >= 18 contribution months: 18.4332 allowances -> paid while used < 18.4332: 19 months
    (35, 15, 12),   # 12-17 months: 11.9816 -> 12 months
    (22, 24, 10),   # under 25: 9.2166 -> 10 months
])
def test_benefit_months_are_capped(age, insured_months, expected_paid):
    hazard = np.zeros(T)
    hazard[0] = 1.0
    group = make_group(hazard, age=age, mean_duration=10_000.0)
    rt = runtime(group, 1, insured=False)
    rt.ring[:] = False
    rt.ring[:insured_months] = True
    rt.ptr = insured_months % 24
    # the person is employed in month 0 (pushes one more insured month); keep the ring sum at ``insured_months``
    rt.ring[rt.ptr] = False
    paid, _ = run_months(rt, group, 1, months=40)
    assert int((paid[:, 0] > 0).sum()) == expected_paid


def test_benefit_amount_and_replacement_rates():
    hazard = np.zeros(T)
    hazard[0] = 1.0
    gross = 96_000.0  # CHF 8,000 / month > low-income threshold
    single = make_group(hazard, mean_duration=10_000.0)
    paid, _ = run_months(runtime(single, 1, insured=True), single, 1, months=3, gross=gross)
    rate = single.netpays[0].tax_rate(np.array([gross]))[0]
    assert paid[1, 0] == pytest.approx(0.7 * 8000.0 * (1 - rate))
    family = make_group(hazard, children=2, mean_duration=10_000.0)
    paid_f, _ = run_months(runtime(family, 1, insured=True), family, 1, months=3, gross=gross)
    assert paid_f[1, 0] == pytest.approx(0.8 * 8000.0 * (1 - family.netpays[0].tax_rate(np.array([gross]))[0]))
    low = make_group(hazard, mean_duration=10_000.0)
    paid_l, _ = run_months(runtime(low, 1, insured=True), low, 1, months=3, gross=36_000.0)  # 3,000 / month
    assert paid_l[1, 0] == pytest.approx(0.8 * 3000.0 * (1 - low.netpays[0].tax_rate(np.array([36_000.0]))[0]))


def test_benefit_is_capped_at_the_alv_ceiling():
    hazard = np.zeros(T)
    hazard[0] = 1.0
    group = make_group(hazard, mean_duration=10_000.0)
    paid, _ = run_months(runtime(group, 1, insured=True), group, 1, months=3, gross=300_000.0)
    rate = group.netpays[0].tax_rate(np.array([300_000.0]))[0]
    ceiling = float(group.netpays[0].limit("alv_ceiling"))
    assert paid[1, 0] == pytest.approx(0.7 * ceiling / 12 * (1 - rate))
    assert 148_200.0 <= ceiling < 150_000.0  # 2026 table value uprated to 2027


def test_expected_unemployment_formula_recursion():
    u = expected_unemployment_share(np.full(5, 0.1), np.ones(5, dtype=bool), 4.0)
    assert u[0] == 0.0 and u[1] == pytest.approx(0.1) and u[2] == pytest.approx(0.1 * 0.75 + 0.9 * 0.1)
    inactive = np.array([True, True, False, True])
    u2 = expected_unemployment_share(np.full(4, 0.1), inactive, 4.0)
    assert u2[2] == 0.0 and u2[3] == 0.0  # the state resets when the job is inactive


@pytest.mark.parametrize("hazard, duration", [(0.0124, 4.04), (0.03, 6.0)])
def test_expected_unemployment_matches_monte_carlo(hazard, duration):
    n = 200_000
    group = make_group(hazard, mean_duration=duration)
    rt = runtime(group, n, insured=True)
    _, weights = run_months(rt, group, n)
    mc = 1.0 - weights.mean(axis=1)
    formula = expected_unemployment_share(group.hazard, group.active, duration)
    assert mc.mean() == pytest.approx(formula.mean(), rel=0.01)
    se = np.sqrt(np.maximum(formula, 1e-6) * (1 - formula) / n)
    assert np.all(np.abs(mc - formula) <= 5 * se + 1e-9)


def test_frozen_weights_equal_one_minus_u():
    group = make_group(0.02, mean_duration=4.0)
    rt = runtime(group, 3, insured=True, frozen=True)
    _, weights = run_months(rt, group, 3)
    u = expected_unemployment_share(group.hazard, group.active, 4.0)
    assert np.allclose(weights, (1.0 - u)[:, None])
    assert rt.months_unemployed[0] == pytest.approx(u.sum())


def test_disabled_runtime_draws_streams_but_pays_nothing():
    group = make_group(0.5)
    rt = EmploymentRuntime([group], T, 5, lambda name: MonthlyStream(1, name, 5), frozen=False, enabled=False,
                           initial_insured=True)
    assert rt.month(0, {"current": np.full(5, 1e5)}, np.ones(5)) == {}
