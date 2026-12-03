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
        assert mine[b["branch_id"]]["p50"] == pytest.approx(b["summary"]["net_worth_end"]["p50"], abs=0.01)
        for g in b["summary"]["goals"]:
            if g["probability"] is not None:
                p, se, _ = mine[b["branch_id"]]["goals"][g["goal_id"]]
                assert p == pytest.approx(g["probability"], abs=1e-4) and se == pytest.approx(g["mc_standard_error"], abs=1e-5)


def test_mc_analyse_pass_and_fail_rules():
    def run(p50, p, se):
        return {"b": {"p5": 0.0, "p50": p50, "p95": 2.0, "goals": {"g": (p, se, "Goal")}}}

    large = run(100_000.0, 0.5, 0.004)
    ok = mc_error.analyse([run(100_900.0, 0.505, 0.011) for _ in range(3)], large)
    assert ok["passed"] and ok["branches"]["b"]["p50_tol"] == 1000.0  # 1 % of 100,000 beats CHF 500
    bad = mc_error.analyse([run(103_000.0, 0.505, 0.011) for _ in range(3)], large)
    assert not bad["medians_ok"] and not bad["passed"]
    far = mc_error.analyse([run(100_000.0, 0.6, 0.011) for _ in range(3)], large)
    assert far["prob_within"] == 0 and not far["passed"]
    small_value = mc_error.analyse([run(1_000.0 + 400.0, 0.5, 0.01)] * 2, run(1_000.0, 0.5, 0.01))
    assert small_value["branches"]["b"]["p50_tol"] == 500.0 and small_value["medians_ok"]
