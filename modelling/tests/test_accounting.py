"""Plan 03 §7.7: cash identity on every path and month for a 3-branch fixture (plus balance sanity)."""

from __future__ import annotations

import numpy as np
import pytest
from engine_helpers import employed_profile, event, make_request, node, student_profile

from fintwin.engine.run import run_request

DEBT = {"debt_id": "D1", "type": "personal_loan", "principal_chf": 12_000.0, "annual_interest_rate": 0.06,
        "monthly_payment_chf": 400.0}


def fixture_request(profile):
    tree = node("root", [], [
        node("job_zh", [event("mv", "move", 6, city_id="zurich", housing_rooms="1"),
                        event("job", "start_job", 6, occupation_id="software_developer", city_id="zurich"),
                        event("car", "one_off", 9, label="Car", amount_chf=15_000)]),
        node("study", [event("st", "start_studies", 3, institution_id="eth_zurich", level="master",
                             field_id="engineering", side_income_mode="fixed", side_income_monthly_chf=1500),
                       event("cut", "recurring_change", 4, label="less leisure", target="leisure",
                             mode="percent", value=-50)]),
    ])
    return make_request(profile, tree, n_paths=400, horizon=60)


@pytest.mark.parametrize("profile", [
    employed_profile(saving=300.0, buffer=2_000.0, debts=[DEBT], cash=3_000.0, flexibility=30),
    student_profile(),
], ids=["employed_with_saving_and_debt", "overdrawn_student"])
def test_cash_identity_on_every_path_and_month(profile):
    out = run_request(fixture_request(profile), profile)
    assert len(out.outcomes) == 3  # baseline + 2 branches
    for o in out.outcomes:
        run = o.run
        previous = np.concatenate([np.full((run.n_paths, 1), profile.state.cash_chf), run.cash[:, :-1]], axis=1)
        residual = run.cash - previous - (run.inflow - run.outflow + run.unfunded - run.saving + run.interest)
        assert np.abs(residual).max() < 1e-7, o.branch.branch_id
        assert np.isfinite(run.cash).all() and np.isfinite(run.net_worth).all()
        assert (run.inflow >= 0).all() and (run.outflow >= 0).all() and (run.saving >= 0).all()


def test_flows_match_the_item_means():
    profile = employed_profile(saving=300.0, buffer=2_000.0, debts=[DEBT])
    out = run_request(fixture_request(profile), profile)
    for o in out.outcomes:
        run = o.run
        direction = np.array([m.direction for m in run.item_meta])
        real = np.array([i in o.timeline.items for i in run.item_ids])
        assert np.allclose(run.inflow.mean(axis=0), run.item_means[(direction == "in") & real].sum(axis=0))
        assert np.allclose(run.outflow.mean(axis=0), run.item_means[(direction == "out") & real].sum(axis=0))


def test_saving_investments_and_debt_balances():
    profile = employed_profile(saving=500.0, buffer=1_000.0, debts=[DEBT], cash=20_000.0)
    run = run_request(make_request(profile, n_paths=300, horizon=36), profile).baseline.run
    assert run.saving.max() == 500.0 and (run.saving.sum(axis=1) > 0).all()
    saved = run.saving.sum(axis=1)
    assert 0.95 * saved[0] < np.median(run.investments[:, -1]) < 1.35 * saved[0]  # invested, returns on top
    assert run.debt[0, 0] < 12_000.0 and run.debt[0, -1] == 0.0  # repaid within 3 years (400/month at 6 %)
    assert np.allclose(run.debt, run.debt[0])  # deterministic schedule
    assert np.allclose(run.net_worth, run.cash + run.investments - run.debt)
    # saving only above buffer + amount
    cash_before = run.cash + run.saving - run.interest  # cash after flows, before interest, before saving
    moved = run.saving > 0
    assert (cash_before[moved] > 1_000.0 + 500.0 - 1e-6).all()


def test_overdraft_pays_the_overdraft_rate():
    profile = student_profile()
    run = run_request(make_request(profile, n_paths=300, horizon=24, options={"include_expected_path": False}),
                      profile).baseline.run
    assert (run.cash[:, 0] < 0).all() and (run.interest[:, 0] < 0).all()
    rate = (1 + 0.12) ** (1 / 12) - 1  # rules.overdraft_interest_annual
    cash_after_flows = run.cash[:, 0] - run.interest[:, 0]
    assert np.allclose(run.interest[:, 0], cash_after_flows * rate)


# -- credit limit (plan 03 §7.7 step 4) ---------------------------------------------------------------------
def deficit_run(flexibility=0, horizon=48, n=300, cash=0.0, **kw):
    profile = employed_profile(income=600.0, cash=cash, flexibility=flexibility, **kw)
    return profile, run_request(make_request(profile, node("root"), n_paths=n, horizon=horizon), profile).baseline.run


def test_deficit_profile_stops_at_the_credit_limit_and_accumulates_unfunded_spending():
    profile, run = deficit_run()
    limit = 10_000.0
    assert run.cash.min() >= -limit - 1e-6 - limit * 0.3 / 12  # only the month's interest can go below the floor
    assert (run.tallies["months_at_credit_limit"] > 24).mean() > 0.9
    assert run.tallies["unfunded_total_chf"].min() > 10_000
    assert np.allclose(run.tallies["unfunded_total_chf"], run.unfunded.sum(axis=1))
    assert ("CREDIT_LIMIT_REACHED" in {c for c, _ in run.warnings})
    previous = np.concatenate([np.full((run.n_paths, 1), profile.state.cash_chf), run.cash[:, :-1]], axis=1)
    residual = run.cash - previous - (run.inflow - run.outflow + run.unfunded - run.saving + run.interest)
    assert np.abs(residual).max() < 1e-7


def test_no_interest_is_charged_beyond_the_floor():
    _, run = deficit_run()
    late = run.interest[:, 12:]
    # interest is on a balance of at most the credit limit: below limit * overdraft rate / 12 (rate < 30 %)
    assert (-late).max() <= 10_000.0 * 0.30 / 12
    # in a steady state the cash after the month stays within one month of interest of the floor
    assert run.cash[:, -1].min() >= -10_000.0 - (-late).max() - 1e-6


def test_flexible_spending_is_cut_before_anything_is_unfunded():
    _, rigid = deficit_run(flexibility=0)
    _, flexible = deficit_run(flexibility=30)
    assert flexible.tallies["unfunded_total_chf"].mean() <= rigid.tallies["unfunded_total_chf"].mean() + 1e-6
    # leisure (flexible) is cut to zero once the limit binds
    k = flexible.item_ids.index("leisure")
    assert flexible.item_means[k, -1] < 0.5 * flexible.item_means[k, 0]


def test_no_credit_limit_event_for_a_solvent_profile():
    profile = employed_profile()
    run = run_request(make_request(profile, node("root"), n_paths=200, horizon=36), profile).baseline.run
    assert run.tallies["months_at_credit_limit"].max() == 0 and run.unfunded.max() == 0
    assert "CREDIT_LIMIT_REACHED" not in {c for c, _ in run.warnings}


def test_expected_path_applies_the_same_limit():
    from fintwin.engine.expected import expected_path
    from fintwin.engine.request import enumerate_branches, parse_request
    from fintwin.engine.streams import GROUPS
    from fintwin.engine.simulate import simulate_branch
    from fintwin.engine.timeline import compile_branch
    profile = employed_profile(income=600.0, cash=0.0, flexibility=0)
    request = parse_request(make_request(profile, node("root"), n_paths=200, horizon=48), profile)
    timeline = compile_branch(profile, enumerate_branches(request)[0], request)
    ep = expected_path(profile, timeline, request)
    assert ep.run.unfunded.sum() > 0 and ep.cash.min() >= -10_000.0 - 10_000.0 * 0.3 / 12
    assert any(li.item_id == "unfunded" for li in ep.line_items)
    many = simulate_branch(profile, timeline, request, freeze=GROUPS, n_paths=5)
    assert np.allclose(many.cash, ep.cash[None, :], atol=1e-9)
    assert "CREDIT_LIMIT_REACHED" in {c for c, _ in ep.run.warnings}


def test_net_worth_includes_the_funding_gap_and_liquid_does_not():
    profile, run = deficit_run()
    gap = np.cumsum(run.unfunded, axis=1)
    assert np.allclose(run.funding_gap, gap) and gap[:, -1].min() > 10_000
    assert np.allclose(run.debt, run.timeline.debt_balance[None, :] + gap)
    assert np.allclose(run.net_worth, run.cash + run.investments - run.debt)
    assert np.allclose(run.liquid, run.cash + run.investments)
    assert np.all(np.diff(run.funding_gap, axis=1) >= -1e-12)  # never repaid automatically


def test_existing_overdraft_beyond_the_limit_books_nothing_in_month_zero():
    profile = employed_profile(income=5_200.0, cash=-16_000.0)
    run = run_request(make_request(profile, node("root"), n_paths=200, horizon=12), profile).baseline.run
    assert run.unfunded[:, 0].max() == 0 and run.tallies["months_at_credit_limit"].max() == 0
    assert run.funding_gap.max() == 0


def test_deficit_start_below_the_limit_keeps_its_floor_at_the_starting_cash():
    profile = employed_profile(income=600.0, cash=-16_000.0)
    run = run_request(make_request(profile, node("root"), n_paths=200, horizon=24), profile).baseline.run
    assert run.unfunded[:, 0].max() > 0  # month 0 already spends more than comes in; the floor is -16,000
    assert run.cash[:, 0].min() >= -16_000.0 - 16_000.0 * 0.3 / 12


def test_run_output_warnings_include_run_time_warnings():
    profile = employed_profile(income=600.0, cash=0.0, flexibility=0)
    out = run_request(make_request(profile, node("root"), n_paths=200, horizon=36), profile)
    assert ("CREDIT_LIMIT_REACHED", "baseline") in {(c, b) for c, _, b in out.warnings}
    assert out.warnings == sorted(set(out.warnings), key=out.warnings.index)  # no duplicates
