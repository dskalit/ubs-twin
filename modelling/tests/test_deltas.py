"""Plan 04 §9: paired differences; the baseline against itself gives 0 and ``p_better = 0``."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest
from test_summary import fake_run

from fintwin.analysis.goals import GoalResult, paired_delta


def goal(gid, p):
    return GoalResult(gid, gid, 1.0, "2027-06", True, p, 0.01)


def test_baseline_against_itself():
    run = fake_run()
    d = paired_delta(run, run, [goal("a", 0.3)], [goal("a", 0.3)])
    assert d["net_worth_end_median_difference"] == 0.0
    assert d["p_better_than_baseline"] == 0.0
    assert d["goal_probability_differences"] == [{"goal_id": "a", "difference": 0.0}]


def test_paired_difference_uses_the_same_path_index():
    base = fake_run()
    shift = np.linspace(-100, 400, base.net_worth.shape[0])
    nw = base.net_worth.copy()
    nw[:, -1] += shift
    branch = SimpleNamespace(net_worth=nw)
    d = paired_delta(branch, base, [goal("a", 0.5)], [goal("a", 0.2)])
    assert d["net_worth_end_median_difference"] == pytest.approx(float(np.median(shift)), abs=0.01)
    assert d["p_better_than_baseline"] == pytest.approx(float((shift > 0).mean()), abs=1e-4)
    assert d["goal_probability_differences"][0]["difference"] == pytest.approx(0.3)


def test_goals_without_probability_are_skipped():
    run = fake_run()
    out = GoalResult("b", "b", 1.0, "2040-01", False, None, None)
    assert paired_delta(run, run, [out], [out])["goal_probability_differences"] == []
