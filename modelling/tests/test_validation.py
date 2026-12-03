"""Plan 06 §5-§7: the validation scripts compute what they claim (small runs; the full runs are scripts)."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

VALIDATION = Path(__file__).resolve().parents[1] / "validation"
sys.path.insert(0, str(VALIDATION))

import calibration  # noqa: E402
import generality  # noqa: E402
import mc_error  # noqa: E402
from common import md_table, non_finite  # noqa: E402

from fintwin.analysis.assemble import scenario_result  # noqa: E402
from fintwin.profile import build_profile, list_profile_ids  # noqa: E402


# -- helpers --------------------------------------------------------------------------------------------------

def test_non_finite_and_table():
    assert non_finite({"a": [1.0, float("nan")], "b": {"c": float("inf")}}) == ["/a[1]", "/b/c"]
    assert md_table(["x", "y"], [(1, 2)]).splitlines()[2] == "| 1 | 2 |"


# -- calibration ----------------------------------------------------------------------------------------------

def test_pit_value_midrank_and_histogram():
    sim = np.arange(100.0)
    assert calibration.pit_value(sim, 49.5) == 0.5
    assert calibration.pit_value(sim, -1.0) == 0.0 and calibration.pit_value(sim, 1e9) == 1.0
    assert calibration.pit_value(np.full(10, 3.0), 3.0) == 0.5  # all ties
    hist = calibration.pit_histogram(np.array([0.0, 0.05, 0.55, 1.0]))
    assert hist.tolist() == [2, 0, 0, 0, 0, 1, 0, 0, 0, 1]


def test_summarise_perfect_calibration_and_targets():
    rng = np.random.default_rng(1)
    pits = rng.uniform(size=4000)
    rows = [{"pit": float(p), "in50": bool(0.25 <= p <= 0.75), "in90": bool(0.05 <= p <= 0.95), "z": 0.0,
             "observed": p, "q05": 0.05, "q95": 0.95, "sim_median": 0.5, "sim_mean": 0.5, "sim_sd": 1.0}
            for p in pits]
    s = calibration.summarise(rows)
    assert abs(s["cov90"] - 0.9) < 0.02 and abs(s["cov50"] - 0.5) < 0.03 and abs(s["mean_pit"] - 0.5) < 0.02
    assert all(s["ok"].values())
    assert "TARGET MET" in calibration.verdict_text(s)
    biased = calibration.summarise([{**r, "pit": 0.9, "in50": False, "in90": False} for r in rows[:100]])
    assert not any(biased["ok"].values()) and "MISSED" in calibration.verdict_text(biased)


def test_draw_users_is_deterministic_and_unique():
    ids = list_profile_ids()
    a = calibration.draw_users(ids, 200)
    assert a == calibration.draw_users(ids, 200) and len(set(a)) == 200
    assert generality.draw_users(ids, 100) == generality.draw_users(ids, 100)


def test_calibration_months_are_months_12_and_24():
    assert calibration.history_and_target_months() == ("2025-12", "2026-12")


@pytest.mark.slow
def test_backtest_user_uses_only_months_1_to_12_and_leaves_the_user_out():
    from fintwin.profile.priors import build_peer_priors

    calibration.install_peer_cache()
    pid = "P00010"
    m12, m24 = calibration.history_and_target_months()
    pp = build_peer_priors(history_end_month=m12, exclude=[pid])
    assert pp.meta["n_profiles"] == 1199 and pp.meta["excluded"] == [pid]
    profile = build_profile(pid, history_end_month=m12, peer_priors=pp)
    assert profile.history.last_month == m12 and profile.history.months_used == 12
    row = calibration.backtest_user(pid, m12, m24, 300)
    assert 0.0 <= row["pit"] <= 1.0 and row["q05"] <= row["q25"] <= row["q75"] <= row["q95"]
    # the same call twice gives the same row (deterministic)
    assert calibration.backtest_user(pid, m12, m24, 300)["pit"] == row["pit"]


# -- generality -----------------------------------------------------------------------------------------------

@pytest.mark.slow
def test_generality_smoke():
    ids = list_profile_ids()
    s1 = generality.run_profiles(ids[:6])
    assert not (s1["exceptions"] or s1["schema"] or s1["nan"])
    s2 = generality.run_trees(generality.draw_users(ids, 2), 200)
    assert not (s2["exceptions"] or s2["schema"] or s2["nan"] or s2["identity"]) and len(s2["times"]) == 2
    assert "PASS" in generality.render(s1, s2)


def test_identity_residual_detects_a_broken_flow():
    from fintwin.engine.run import run_request

    from engine_helpers import employed_profile, make_request

    profile = employed_profile()
    run = run_request(make_request(profile, n_paths=200, horizon=12), profile).baseline.run
    assert generality.identity_residual(run, profile.state.cash_chf) < 1e-7
    run.cash[3, 5] += 1.0
    assert generality.identity_residual(run, profile.state.cash_chf) > 0.5


# -- Monte Carlo error ----------------------------------------------------------------------------------------

def test_mc_summary_matches_the_reported_result(example_request):
    profile = build_profile(example_request["profile_id"])
    req = {**example_request, "n_paths": 400, "seed": 3}
    mine = mc_error.summarise_run(profile, req, 400, 3)
    reported = scenario_result(profile, req, analysis_n_paths=200)
    for b in reported["branches"]:
        m = mine[b["branch_id"]]
        assert m["p50"] == pytest.approx(b["summary"]["net_worth_end"]["p50"], abs=0.01)
        assert m["se_p50"] == pytest.approx(b["summary"]["net_worth_end_mc_se"]["p50"], abs=0.01)
        delta = b["summary"]["delta_vs_baseline"]
        assert m["delta"] == (None if delta is None else delta["net_worth_end_median_difference"])
        for g in b["summary"]["goals"]:
            if g["probability"] is not None:
                p, se, _ = m["goals"][g["goal_id"]]
                assert p == pytest.approx(g["probability"], abs=1e-4) and se == pytest.approx(g["mc_standard_error"], abs=1e-5)


def mc_run(p50=100_000.0, se=2_000.0, delta=20_000.0, p=0.5, pse=0.011):
    """One synthetic run: a baseline and one branch."""
    return {"base": {"p5": 0.0, "p50": 50_000.0, "p95": 2.0, "se_p50": 1_000.0, "delta": None,
                     "goals": {"g": (0.5, 0.01, "Goal")}},
            "b": {"p5": 0.0, "p50": p50, "p95": 2.0, "se_p50": se, "delta": delta, "goals": {"g": (p, pse, "Goal")}}}


def mc_series(p50s, deltas, **kw):
    return [{**mc_run(p50=a, delta=d, **kw), "base": {**mc_run()["base"], "p50": 49_000.0 + 2_000.0 * (i % 2)}}
            for i, (a, d) in enumerate(zip(p50s, deltas, strict=True))]


def test_mc_analyse_passes_when_all_three_rules_hold():
    large = mc_run(p50=100_000.0, delta=20_000.0, p=0.5)
    small = mc_series([98_000.0, 102_000.0, 99_000.0, 101_000.0], [19_900.0, 20_100.0, 20_000.0, 19_950.0],
                      p=0.505)
    a = mc_error.analyse(small, large)
    assert a["baseline_id"] == "base" and a["delta_tol"] == 500.0  # 1 % of 50,000 is below CHF 500
    assert a["a_ok"] and a["b_ok"] and a["c_ok"] and a["passed"]
    assert a["branches"]["b"]["ratio"] == pytest.approx(2_000.0 / np.std([98e3, 102e3, 99e3, 101e3], ddof=1))


def test_mc_rule_a_ratio_band():
    large = mc_run()
    wide = mc_error.analyse(mc_series([90_000.0, 110_000.0, 95_000.0, 105_000.0], [20_000.0] * 4), large)
    assert wide["branches"]["b"]["ratio"] < 0.7 and not wide["a_ok"] and not wide["passed"]
    narrow = mc_error.analyse(mc_series([99_900.0, 100_100.0, 99_950.0, 100_050.0], [20_000.0] * 4), large)
    assert narrow["branches"]["b"]["ratio"] > 1.3 and not narrow["a_ok"]
    assert mc_error.analyse(mc_series([100_000.0] * 3, [20_000.0] * 3, se=0.0), large)["branches"]["b"]["ratio"] == 1.0


def test_mc_rule_b_paired_difference_tolerance():
    large = mc_run(p50=100_000.0)
    ok = mc_error.analyse(mc_series([98e3, 102e3, 99e3, 101e3], [19_800.0, 20_200.0, 20_000.0, 20_000.0]), large)
    assert ok["b_ok"] and ok["delta_tol"] == 500.0
    bad = mc_error.analyse(mc_series([98e3, 102e3, 99e3, 101e3], [18_000.0, 22_000.0, 20_000.0, 20_000.0]), large)
    assert not bad["b_ok"] and bad["branches"]["b"]["delta"]["sd"] > 500.0
    assert bad["passed"]  # (b) is reported, not blocking
    big_base = {**large, "base": {**large["base"], "p50": 1_000_000.0}}  # 1 % of 1,000,000 = 10,000
    assert mc_error.analyse(mc_series([98e3, 102e3, 99e3, 101e3], [18_000.0, 22_000.0, 20_000.0, 20_000.0]), big_base)["b_ok"]


def test_mc_rule_c_probabilities_and_exclusion():
    large = mc_run(p=0.5)
    far = mc_error.analyse(mc_series([99e3, 101e3, 100e3], [20_000.0] * 3, p=0.6), large)
    assert far["c_within"] == 3 and far["c_n"] == 6 and not far["c_ok"] and not far["passed"]  # only the baseline goal fits
    # a large-run probability below 1 % or above 99 % is excluded however far the small runs are
    for p_large in (0.005, 0.995):
        excl = mc_error.analyse(mc_series([99e3, 101e3, 100e3], [20_000.0] * 3, p=0.3), mc_run(p=p_large))
        assert excl["c_ok"] and excl["c_n"] == 3 and excl["branches"]["b"]["goals"]["g"]["excluded"]  # only the baseline goal is checked


def test_mc_render_states_computed_numbers_and_no_old_rule():
    large = mc_run()
    a = mc_error.analyse(mc_series([98e3, 102e3, 99e3, 101e3], [19_800.0, 20_200.0, 20_000.0, 20_000.0]), large)
    text = mc_error.render(a, {"small": 2000, "large": 20000, "n_seeds": 4}, 1.0)
    assert "Verdict: PASS" in text and "(a)" in text and "(b)" in text and "(c)" in text
    assert "90 %" not in text and "only goal" not in text and "below 0.1 %" not in text
    failed = mc_error.render(mc_error.analyse(mc_series([90e3, 110e3, 95e3, 105e3], [20_000.0] * 4), large),
                             {"small": 2000, "large": 20000, "n_seeds": 4}, 1.0)
    assert "Verdict: FAIL" in failed and "outside in 1 branch(es): b" in failed


def test_order_of_magnitude():
    assert mc_error.order_of_magnitude(27_500) == "30,000" and mc_error.order_of_magnitude(149) == "100"
    assert mc_error.order_of_magnitude(0) == "n/a"
