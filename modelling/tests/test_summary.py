"""Plan 04 §9: quantiles, year points, real values, goal probability and standard error on synthetic arrays."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from fintwin.analysis.goals import goal_probability, goal_results
from fintwin.analysis.summary import (
    output_points,
    quantile_mc_se,
    quantile_series,
    quantile_values,
    series_block,
    summary_metrics,
)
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


def test_mc_se_of_the_median_of_a_normal_sample():
    # asymptotically sd(median) = sigma * sqrt(pi / 2) / sqrt(N)
    n, sigma = 2000, 1000.0
    rng = np.random.default_rng(7)
    draws = [quantile_mc_se(rng.normal(5000.0, sigma, n), (5, 25, 50, 75, 95)) for _ in range(20)]  # one SE is noisy
    se = {k: float(np.mean([d[k] for d in draws])) for k in draws[0]}
    assert list(se) == ["p5", "p25", "p50", "p75", "p95"]
    assert se["p50"] == pytest.approx(sigma * np.sqrt(np.pi / 2) / np.sqrt(n), rel=0.15)
    assert se["p5"] > se["p25"] and se["p95"] > se["p75"]  # tails are less precise than the centre


def test_mc_se_matches_seed_to_seed_spread_of_the_median():
    rng = np.random.default_rng(11)
    medians = [np.median(rng.lognormal(10, 0.8, 2000)) for _ in range(300)]
    ses = [quantile_mc_se(rng.lognormal(10, 0.8, 2000), (50,))["p50"] for _ in range(30)]
    assert np.mean(ses) == pytest.approx(np.std(medians, ddof=1), rel=0.2)


def test_mc_se_small_n_and_clipping():
    assert quantile_mc_se(np.array([42.0]), (5, 50, 95)) == {"p5": 0.0, "p50": 0.0, "p95": 0.0}
    x = np.arange(1.0, 11.0)  # N = 10: for p5, j- = 0.5 - 1.96 * 0.69 < 1 is clipped to 1; j+ = ceil(1.85) = 2
    se = quantile_mc_se(x, (5, 95, 50))
    assert se["p5"] == pytest.approx(1.0 / (2 * 1.96), abs=0.01)  # x_(2) - x_(1) = 1
    assert se["p95"] == pytest.approx(2.0 / (2 * 1.96), abs=0.01)  # j- = floor(8.15) = 8, j+ clipped to 10: x_(10) - x_(8)
    # median: j- = floor(5 - 1.96 * 1.58) = 1, j+ = ceil(8.1) = 9 -> x_(9) - x_(1) = 8
    assert se["p50"] == pytest.approx(8.0 / (2 * 1.96), abs=0.01)
    assert quantile_mc_se(np.array([3.0, 3.0, 3.0, 3.0]), (50,)) == {"p50": 0.0}  # ties
    assert quantile_mc_se(np.array([5.0, 1.0, 3.0]), (50,)) == quantile_mc_se(np.array([1.0, 3.0, 5.0]), (50,))  # unsorted


def test_summary_metrics_include_mc_se():
    run = fake_run()
    s = summary_metrics(run, (5, 50, 95))
    assert list(s["net_worth_end_mc_se"]) == list(s["net_worth_end"]) and min(s["net_worth_end_mc_se"].values()) > 0
    assert s["net_worth_end_mc_se"] == quantile_mc_se(run.net_worth[:, -1], (5, 50, 95))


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
