"""Plan 04 §9: quantiles, year-resolution points, real values, goal probability and standard error on synthetic arrays."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from fintwin.analysis.goals import goal_probability, goal_results
from fintwin.analysis.summary import output_points, quantile_series, quantile_values, series_block, summary_metrics
from fintwin.profile.models import Goal


def fake_run(N=1000, T=30, start="2027-01"):
    rng = np.random.default_rng(1)
    cash = np.cumsum(rng.normal(100, 300, (N, T)), axis=1) - 500.0
    inv = np.full((N, T), 50.0)
    debt = np.full((N, T), 10.0)
    price = np.cumprod(np.full((N, T), 1.001), axis=1)
    months = [f"{2027 + (k // 12)}-{k % 12 + 1:02d}" for k in range(T)]
    return SimpleNamespace(cash=cash, investments=inv, debt=debt, net_worth=cash + inv - debt, liquid=cash + inv,
                           price_index=price, months=months, tallies={"months_cash_negative": (cash < 0).sum(axis=1)})


def test_quantiles_are_numpy_linear():
    x = np.arange(101, dtype=float)
    assert quantile_values(x, (5, 50, 95)) == {"p5": 5.0, "p50": 50.0, "p95": 95.0}
    arr = np.array([[1.0, 10.0], [2.0, 20.0], [4.0, 40.0]])
    assert quantile_series(arr, [0, 1], (50,)) == {"p50": [2.0, 20.0]}


def test_year_resolution_points():
    assert output_points(5, "month") == [0, 1, 2, 3, 4]
    assert output_points(24, "year") == [11, 23]
    assert output_points(30, "year") == [11, 23, 29]
    assert output_points(8, "year") == [7]


def test_series_block_year_months_and_shape():
    run = fake_run(T=30)
    block = series_block(run, (5, 50, 95), "year")
    assert block["months"] == ["2027-12", "2028-12", "2029-06"]
    assert set(block) == {"months", "cash", "investments", "debt", "net_worth", "liquid"}
    assert all(len(v) == 3 for v in block["net_worth"].values())
    assert list(block["cash"]) == ["p5", "p50", "p95"]


def test_summary_metrics_and_real_value():
    run = fake_run()
    s = summary_metrics(run, (5, 50, 95))
    nw = run.net_worth[:, -1]
    assert s["net_worth_end"]["p50"] == pytest.approx(np.median(nw), abs=0.01)
    assert s["net_worth_end_real"]["p50"] == pytest.approx(np.median(nw / run.price_index[:, -1]), abs=0.01)
    assert s["p_cash_negative_ever"] == pytest.approx((run.cash < 0).any(axis=1).mean(), abs=1e-4)
    assert s["p_cash_negative_end"] == pytest.approx((run.cash[:, -1] < 0).mean(), abs=1e-4)
    assert s["cash_low_p5"] == pytest.approx(np.percentile(run.cash.min(axis=1), 5), abs=0.01)
    assert s["median_months_cash_negative"] == np.median((run.cash < 0).sum(axis=1))


def test_goal_probability_and_standard_error():
    p, se = goal_probability(np.array([1.0, 2, 3, 4]), 3.0)
    assert p == 0.5 and se == pytest.approx(np.sqrt(0.25 / 4))
    p0, se0 = goal_probability(np.zeros(10), 1.0)
    assert (p0, se0) == (0.0, 0.0)


def test_goals_in_and_out_of_horizon():
    run = fake_run(T=24)
    goals = [Goal(goal_id="g1", name="A", type="other", target_chf=400.0, target_month="2028-06", priority="high"),
             Goal(goal_id="g2", name="B", type="other", target_chf=1.0, target_month="2030-01", priority="low"),
             Goal(goal_id="g3", name="C", type="other", target_chf=1.0, target_month="2026-06", priority="low")]
    a, b, c = goal_results(goals, run)
    assert a.in_horizon and a.probability == pytest.approx((run.liquid[:, 17] >= 400).mean())
    assert a.mc_standard_error == pytest.approx(np.sqrt(a.probability * (1 - a.probability) / 1000))
    assert not b.in_horizon and b.probability is None and b.mc_standard_error is None and not b.before_start
    assert not c.in_horizon and c.before_start
