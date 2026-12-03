"""``invest_monthly`` (plan 03 §4.6, §7.7): replaces the preference saving; returns from ``macro.csv``."""

from __future__ import annotations

import numpy as np
import pytest
from engine_helpers import compile_tree, employed_profile, event, make_request, node

from fintwin.engine.run import run_request
from fintwin.reference.lookup import lookup


def long_run(risk, stat):
    return lookup("macro", "annual_rate", stat, {"series": f"portfolio_return_{risk}"}, period="long_run")


def test_saving_and_returns_are_replaced_from_the_start_month():
    profile = employed_profile(saving=100.0)  # profile risk tolerance: medium
    tl = compile_tree(profile, node("root", [event("i", "invest_monthly", 6, amount_chf=700,
                                                   risk_tolerance="high")]), horizon=36)[0]
    inv = tl.invest
    assert inv.saving[5] == 100.0 and inv.saving[6] == 700.0 and inv.saving[35] == 700.0
    assert inv.return_mean[5] == pytest.approx(long_run("medium", "mean").value)
    assert inv.return_mean[6] == pytest.approx(long_run("high", "mean").value)
    assert inv.return_sd[6] == pytest.approx(long_run("high", "sd").value)
    assert [(a, b) for a, b, _ in inv.segments] == [(0, 6), (6, 36)]
    sources = {i.source_id for i in tl.macro.inputs}
    assert long_run("high", "mean").source_id in sources


def test_default_style_is_medium_and_a_later_event_replaces_an_earlier_one():
    profile = employed_profile()
    tree = node("root", [event("a", "invest_monthly", 0, amount_chf=200),
                         event("b", "invest_monthly", 12, amount_chf=900, risk_tolerance="low")])
    inv = compile_tree(profile, tree, horizon=36)[0].invest
    assert inv.saving[0] == 200 and inv.saving[11] == 200 and inv.saving[12] == 900
    assert inv.return_mean[0] == pytest.approx(long_run("medium", "mean").value)
    assert inv.return_mean[12] == pytest.approx(long_run("low", "mean").value)


def test_branches_differ_by_risk_but_share_the_return_draws():
    profile = employed_profile(cash=30_000.0, income=6000.0)
    tree = node("root", [], [
        node("low", [event("a", "invest_monthly", 0, amount_chf=800, risk_tolerance="low")]),
        node("high", [event("b", "invest_monthly", 0, amount_chf=800, risk_tolerance="high")])])
    out = run_request(make_request(profile, tree, horizon=120, n_paths=2000), profile)
    low, high, base = (out.by_id(b).run for b in ("root/low", "root/high", "baseline"))
    assert low.saving.max() == 800 and base.saving.max() == 0
    assert np.median(high.investments[:, -1]) > np.median(low.investments[:, -1]) > 0
    # same macro/returns stream: the log return paths are perfectly correlated across styles
    assert np.corrcoef(low.tallies["avg_investment_return"], high.tallies["avg_investment_return"])[0, 1] > 0.999
    # expected path (everything frozen): the investment saving is a line item with its own trace
    saving = next(li for li in out.by_id("root/low").expected.line_items if li.item_id == "saving")
    assert saving.values[1] == 800 and any(i.name == "monthly amount to invest" for i in saving.segments[0].inputs)


def test_saving_only_when_cash_exceeds_buffer_plus_amount():
    profile = employed_profile(cash=500.0, buffer=3_000.0)
    tree = node("root", [event("i", "invest_monthly", 0, amount_chf=400)])
    run = run_request(make_request(profile, tree, horizon=12, n_paths=200), profile).by_id("root").run
    saved = run.saving > 0
    assert saved.any() and (~saved).any()  # only in months in which cash stays above buffer 3,000 after saving
    assert run.cash[saved].min() > 3_000.0
