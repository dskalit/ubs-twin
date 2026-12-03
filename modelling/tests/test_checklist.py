"""Judges' technical-validation checklist (``evaluation/technical-validation.md`` §1-§7) mapped to evidence
(plan 07 §C1, plan 06). One test, or a small group, per checklist item, on the real engine.

Extreme values (zero rates, negative returns) are set by replacing the compiled timeline's ``macro`` or
``invest`` specification with ``dataclasses.replace``; production code is never changed.
"""

from __future__ import annotations

import copy
import dataclasses
import json

import numpy as np
import pytest
from engine_helpers import (EXAMPLE_REQUEST, REPO_ROOT, compile_tree, employed_profile, event, make_request, node,
                            student_profile)

from fintwin.analysis.assemble import scenario_result
from fintwin.engine import employment
from fintwin.engine.errors import RequestError
from fintwin.engine.items import InvestSpec
from fintwin.engine.run import run_request
from fintwin.engine.simulate import simulate_branch
from fintwin.profile.models import Profile

DEBT = {"debt_id": "D1", "type": "personal_loan", "principal_chf": 12_000.0, "annual_interest_rate": 0.06,
        "monthly_payment_chf": 400.0}
LEAN = {"include_uncertainty_breakdown": False, "include_value_of_information": False}


# -- helpers ------------------------------------------------------------------------------------------------
def restate(profile: Profile, **state) -> Profile:
    """Copy of ``profile`` with other opening balances (``cash_chf``, ``investments_chf``, ``debts``)."""
    doc = profile.model_dump(by_alias=True, mode="json")
    doc["state"].update(state)
    return Profile.model_validate(doc)


def cash_residual(run, cash0: float) -> np.ndarray:
    """``cash_t - cash_{t-1} - (inflow - outflow + unfunded - saving + interest)`` per path and month."""
    previous = np.concatenate([np.full((run.n_paths, 1), cash0), run.cash[:, :-1]], axis=1)
    return run.cash - previous - (run.inflow - run.outflow + run.unfunded - run.saving + run.interest)


def item(run, item_id: str) -> np.ndarray:
    """Mean over paths of an item's monthly amount, ``(T,)``."""
    return run.item_means[run.item_ids.index(item_id)]


def simulate(profile, tree=None, *, index: int = 0, n: int = 200, horizon: int = 36, freeze=None, patch=None):
    """Compile branch ``index`` (0 = baseline) of ``tree``, optionally patch the timeline, simulate it."""
    timeline, request = compile_tree(profile, tree or node("root"), index, n_paths=n, horizon=horizon)
    if patch is not None:
        timeline = patch(timeline)
    return simulate_branch(profile, timeline, request, freeze)


def lean_result(profile, tree, **kw) -> dict:
    return scenario_result(profile, make_request(profile, tree, options=LEAN, **kw))


# =============================================================================================================
# §1 Reproducibility
# =============================================================================================================
def test_s1_same_request_and_seed_reproduce_the_same_results():
    """§1 Reproducibility: "Can the same deterministic inputs reproduce the same results?" The same request
    and seed give an identical engine digest and an identical ScenarioResult; another seed does not."""
    profile = student_profile()
    doc = {**copy.deepcopy(EXAMPLE_REQUEST), "n_paths": 300, "horizon_months": 36}
    assert run_request(doc, profile).to_json() == run_request(doc, profile).to_json()
    a = json.dumps(scenario_result(profile, doc), sort_keys=True)
    b = json.dumps(scenario_result(profile, doc), sort_keys=True)
    assert a == b
    other = json.dumps(scenario_result(profile, {**doc, "seed": doc["seed"] + 1}), sort_keys=True)
    assert other != a


def test_s1_the_full_api_path_returns_identical_bytes(tmp_path):
    """§1 Reproducibility: "Can the same deterministic inputs reproduce the same results?" Two separate API
    applications (empty caches, so both really compute) answer the same request with identical bytes."""
    from fastapi.testclient import TestClient

    from fintwin.api.app import create_app

    request = {**copy.deepcopy(EXAMPLE_REQUEST), "n_paths": 200, "horizon_months": 48, "options": LEAN}
    bodies = []
    for name in ("first", "second"):
        client = TestClient(create_app(tmp_path / name))
        assert client.post("/profiles/dataset/P00001").status_code == 200
        response = client.post("/scenarios/run", content=json.dumps(request).encode())
        assert response.status_code == 200, response.content[:300]
        assert response.headers["x-cache"] == "miss"
        bodies.append(response.content)
    assert bodies[0] == bodies[1] and len(bodies[0]) > 10_000


def test_s1_seed_horizon_currency_and_units_are_visible():
    """§1 Reproducibility: "Are random seeds and sampling assumptions recorded for stochastic methods? Are the
    time horizon, currency, and units visible?" The result carries seed, n_paths, start month, horizon and
    quantiles; the contract states the currency; the units sit in the field names."""
    profile = employed_profile()
    result = lean_result(profile, node("root"), n_paths=200, horizon=24, seed=7)
    assert (result["seed"], result["n_paths"], result["horizon_months"]) == (7, 200, 24)
    assert result["start_month"] and result["quantiles"] == [5, 25, 50, 75, 95]
    schema = json.loads((REPO_ROOT / "contracts" / "scenario-result.schema.json").read_text("utf-8"))
    assert "CHF" in schema["description"] and "nominal" in schema["description"]
    assert {"net_flow_mean_chf"} <= set(result["confidence"])


# =============================================================================================================
# §2 Cash-flow identities
# =============================================================================================================
@pytest.mark.parametrize("profile", [
    employed_profile(saving=300.0, buffer=2_000.0, debts=[DEBT], cash=3_000.0, flexibility=30),
    student_profile(),
], ids=["employed_with_saving_and_debt", "overdrawn_student"])
def test_s2_cash_identity_on_every_path_and_month(profile):
    """§2 Cash-flow identities: "opening cash plus net transactions equals closing cash". On every path, month
    and branch (and on the expected path): cash_t - cash_{t-1} = inflow - outflow + unfunded - saving + interest."""
    doc = {**copy.deepcopy(EXAMPLE_REQUEST), "n_paths": 200, "horizon_months": 48}
    out = run_request(doc, profile)
    assert len(out.outcomes) >= 3
    for o in out.outcomes:
        assert np.abs(cash_residual(o.run, profile.state.cash_chf)).max() < 1e-7, o.branch.branch_id
        assert np.abs(cash_residual(o.expected.run, profile.state.cash_chf)).max() < 1e-7
        assert np.isfinite(o.run.cash).all()


def test_s2_checklist_example_opening_plus_income_minus_expenses():
    """§2 Cash-flow identities, worked example (opening 8,000 + income - expenses = closing): with all
    uncertainty frozen, closing cash of month 0 is the opening cash plus income minus expenses minus saving
    plus interest, computed here from the line items."""
    profile = employed_profile(cash=8_000.0)
    run = simulate(profile, horizon=12, freeze=["habits", "salary", "macro", "shocks"])
    income = sum(item(run, i) for i, m in zip(run.item_ids, run.item_meta, strict=True)
                 if m.direction == "in" and i in run.timeline.items)
    expenses = sum(item(run, i) for i, m in zip(run.item_ids, run.item_meta, strict=True)
                   if m.direction == "out" and i in run.timeline.items)
    closing = 8_000.0 + income[0] - expenses[0] + run.interest[0, 0] - run.saving[0, 0] + run.unfunded[0, 0]
    assert run.cash[0, 0] == pytest.approx(closing, abs=1e-6)


# =============================================================================================================
# §3 Asset and liability consistency
# =============================================================================================================
def test_s3_net_worth_is_assets_minus_liabilities():
    """§3 Asset and liability consistency: "NW_t = A_t - L_t". net_worth = cash + investments + home_value -
    debt on every path and month, including a branch that buys a home (home value and mortgage)."""
    profile = employed_profile(cash=200_000.0, income=9_000.0, saving=300.0, debts=[DEBT])
    home = dict(price_chf=650_000, city_id="lausanne", property_type="apartment", rooms="3",
                down_payment_chf=150_000)
    out = run_request(make_request(profile, node("root", [event("h", "buy_home", 6, **home)]), n_paths=200,
                                   horizon=36), profile)
    for o in out.outcomes:
        run = o.run
        assert np.allclose(run.net_worth, run.cash + run.investments + run.home_value - run.debt)
    bought = out.by_id("root").run
    assert (bought.home_value[:, 6:] > 0).all() and (bought.debt[:, 6] > 400_000).all()
    assert np.allclose(bought.liquid, bought.cash + bought.investments)


def test_s3_cash_to_investment_transfer_does_not_reduce_net_worth():
    """§3 Asset and liability consistency: "A CHF 500 transfer from cash into investments should not reduce net
    worth by CHF 500, before fees and market movements." invest_monthly 500 moves cash to investments; net
    worth differs from the baseline only by that month's market return, and the transfer is not an expense."""
    profile = employed_profile(cash=8_000.0)
    tree = node("root", [], [node("a", [event("inv", "invest_monthly", 0, amount_chf=500, risk_tolerance="medium")])])
    base = simulate(profile, tree, index=0)
    invested = simulate(profile, tree, index=1)
    assert (invested.saving[:, 0] == 500).all() and (base.saving[:, 0] == 0).all()
    assert np.allclose(invested.outflow, base.outflow)  # the transfer is not consumption
    assert np.allclose(invested.cash[:, 0], base.cash[:, 0] - 500, atol=1.0)
    d_nw = invested.net_worth[:, 0] - base.net_worth[:, 0]
    assert np.abs(d_nw).max() < 0.2 * 500  # a market move of that month at most, never -500
    frozen_base = simulate(profile, tree, index=0, freeze=["macro"])
    frozen = simulate(profile, tree, index=1, freeze=["macro"])
    assert (frozen.net_worth[:, 0] - frozen_base.net_worth[:, 0]).min() == pytest.approx(0.0, abs=5.0)


def test_s3_loan_principal_repayment_reduces_cash_and_debt_interest_is_the_expense():
    """§3 Asset and liability consistency: "Debt principal repayment should reduce cash and debt; interest is an
    expense." A loan of CHF 12,000 at 6 % with CHF 400 a month: the payment leaves cash; debt falls by payment
    minus interest; net worth falls by the interest only (against the same person without the loan)."""
    with_debt = employed_profile(cash=20_000.0, debts=[DEBT])
    without = restate(with_debt, debts=[])
    run, ref = simulate(with_debt, horizon=24), simulate(without, horizon=24)
    pay = item(run, "debt_payment:D1")
    r_m = 1.06 ** (1 / 12) - 1
    previous = np.concatenate([[12_000.0], run.debt[0, :-1]])
    interest = previous * r_m
    assert np.allclose(pay, 400.0) and np.allclose(run.debt, run.debt[0])  # deterministic schedule
    assert np.allclose(run.debt[0] - previous, interest - pay)  # principal repaid = payment - interest
    assert (pay - interest > 0).all() and (run.debt[0, 0] < 12_000.0)
    assert np.allclose(ref.cash[:, 0] - run.cash[:, 0], 400.0, atol=0.5)  # payment reduces cash
    d_nw = ref.net_worth - run.net_worth  # loss of net worth compared with the same person without loan
    extra = ref.interest - run.interest  # interest earned on the cash the loan did not take (a few CHF)
    assert np.allclose(d_nw[:, 0], 12_000.0 + interest[0] + extra[:, 0], atol=1e-6)  # opening loan + interest
    assert np.allclose(d_nw[:, 1:] - d_nw[:, :-1], interest[None, 1:] + extra[:, 1:], atol=1e-6)  # then only interest


def test_s3_home_amortisation_reduces_cash_and_debt_interest_is_an_expense():
    """§3 Asset and liability consistency: "Debt principal repayment should reduce cash and debt; interest is an
    expense." For a mortgage the amortisation item equals the fall of debt; the interest is a separate cost."""
    profile = employed_profile(cash=200_000.0, income=9_000.0)
    home = dict(price_chf=650_000, city_id="lausanne", property_type="apartment", rooms="3",
                down_payment_chf=150_000)
    run = run_request(make_request(profile, node("root", [event("h", "buy_home", 6, **home)]), n_paths=200,
                                   horizon=36), profile).by_id("root").run
    amort, interest = item(run, "mortgage_amortisation:h"), item(run, "mortgage_interest:h")
    meta = {m.item_id: m for m in run.item_meta}
    assert meta["mortgage_interest:h"].direction == "out" and meta["mortgage_interest:h"].class_ != "balance_flow"
    assert np.allclose(run.debt[:, 6:-1] - run.debt[:, 7:], amort[None, 7:], atol=1e-6) and amort[7] > 0
    assert (interest[6:] > 0).all()


# =============================================================================================================
# §4 Scenario isolation
# =============================================================================================================
def isolation_outcomes():
    profile = employed_profile()
    move = dict(city_id="lausanne", moving_cost_chf=0)
    tree = node("root", [], [
        node("small", [event("m1", "move", 12, housing_rooms="1", **move)]),
        node("large", [event("m2", "move", 12, housing_rooms="4", **move)]),
        node("leisure", [event("c1", "recurring_change", 6, label="less leisure", target="leisure",
                               mode="percent", value=-50)]),
        node("both", [event("m3", "move", 12, housing_rooms="4", **move),
                      event("c2", "recurring_change", 6, label="less leisure", target="leisure",
                            mode="percent", value=-50)]),
    ])
    return run_request(make_request(profile, tree, n_paths=300, horizon=36), profile)


def test_s4_changing_one_parameter_changes_only_the_expected_outputs():
    """§4 Scenario isolation: "Change one assumption while keeping others fixed. Verify that the appropriate
    outputs change. Avoid accidental changes to unrelated scenario parameters." Changing the rooms of a move
    changes rent from the move month on; groceries and every other item are unchanged, and so is rent before
    the move and in the sibling branches that do not move."""
    out = isolation_outcomes()
    base = out.baseline.run
    small, large = out.by_id("root/small").run, out.by_id("root/large").run
    other = out.by_id("root/leisure").run
    assert np.allclose(item(small, "rent")[:12], item(base, "rent")[:12])
    assert not np.allclose(item(small, "rent")[12:], item(large, "rent")[12:])
    assert item(large, "rent")[12:].mean() > item(small, "rent")[12:].mean()
    for run in (small, large, other):
        for item_id in base.item_ids:
            if item_id in ("rent", "leisure", "interest", "overdraft_interest", "saving", "unfunded"):
                continue
            if item_id in run.item_ids:
                assert np.allclose(item(run, item_id), item(base, item_id)), item_id
    assert np.allclose(item(other, "rent"), item(base, "rent"))  # the leisure branch leaves rent alone
    assert np.allclose(item(small, "leisure"), item(base, "leisure"))  # the move leaves leisure alone
    assert np.allclose(item(other, "leisure")[:6], item(base, "leisure")[:6])
    assert (item(other, "leisure")[6:] < item(base, "leisure")[6:]).all()


def test_s4_combined_interventions_are_the_sum_of_their_parts():
    """§4 Scenario isolation: "Document interactions when combining multiple interventions." The combined branch
    (bigger flat from month 12 and less leisure from month 6) has the rent of the move branch and the leisure of
    the leisure branch; its net-worth effect is the sum of the two single effects (no hidden interaction; the
    only cross term is interest on cash, a few CHF)."""
    out = isolation_outcomes()
    base, both = out.baseline.run, out.by_id("root/both").run
    assert np.allclose(item(both, "rent"), item(out.by_id("root/large").run, "rent"))
    assert np.allclose(item(both, "leisure"), item(out.by_id("root/leisure").run, "leisure"))
    effect = {b: np.median(out.by_id(b).run.net_worth[:, -1] - base.net_worth[:, -1])
              for b in ("root/large", "root/leisure", "root/both")}
    assert effect["root/both"] == pytest.approx(effect["root/large"] + effect["root/leisure"], abs=50.0)


# =============================================================================================================
# §5 Boundary and stress cases
# =============================================================================================================
def test_s5_zero_income_makes_the_liquidity_effect_visible():
    """§5 Boundary: "Zero income -> cash-flow and liquidity effects are visible". Income cut by 100 % from month
    2: income is exactly 0, cash turns negative, spending that cannot be financed shows as a funding gap and a
    CREDIT_LIMIT_REACHED warning."""
    profile = employed_profile(cash=8_000.0)
    tree = node("root", [], [node("a", [event("z", "recurring_change", 2, label="no income", target="income_main",
                                              mode="percent", value=-100)])])
    out = run_request(make_request(profile, tree, n_paths=300, horizon=36), profile)
    run = out.by_id("root/a").run
    assert np.allclose(item(run, "income_main")[2:], 0.0)
    assert (run.cash.min(axis=1) < 0).mean() > 0.95 and run.funding_gap[:, -1].min() > 0
    assert "CREDIT_LIMIT_REACHED" in {c for c, _ in run.warnings}
    assert np.median(run.net_worth[:, -1]) < np.median(out.baseline.run.net_worth[:, -1])
    assert np.abs(cash_residual(run, 8_000.0)).max() < 1e-7


def test_s5_zero_interest_rates_do_not_break_anything():
    """§5 Boundary: "Zero interest rate -> no divide-by-zero errors". Savings and overdraft rates, the loan rate
    and portfolio returns set to 0: results are finite, interest is exactly 0, the loan amortises linearly."""
    profile = employed_profile(cash=-3_000.0, saving=0.0, debts=[{**DEBT, "annual_interest_rate": 0.0}])

    def zero(tl):
        macro = dataclasses.replace(tl.macro, savings_rate=0.0, overdraft_rate=0.0, return_mean=0.0, return_sd=0.0)
        invest = InvestSpec(tl.invest.saving, np.zeros(tl.T), np.zeros(tl.T))
        return dataclasses.replace(tl, macro=macro, invest=invest)

    with np.errstate(all="raise"):
        run = simulate(profile, horizon=48, patch=zero)
    for array in (run.cash, run.investments, run.debt, run.net_worth, run.interest):
        assert np.isfinite(array).all()
    assert (run.interest == 0).all() and np.abs(cash_residual(run, -3_000.0)).max() < 1e-7
    assert run.debt[0, 0] == pytest.approx(11_600.0) and run.debt[0, 29] == pytest.approx(0.0, abs=1e-6)


def test_s5_negative_investment_return_lowers_the_portfolio_consistently():
    """§5 Boundary: "Negative investment return -> portfolio value responds consistently". With a yearly log return
    of -30 % and no randomness, investments follow I0 * exp(-0.3 t / 12), and net worth falls by exactly the
    portfolio loss against the same run with return 0 (cash is untouched)."""
    profile = restate(employed_profile(cash=8_000.0), investments_chf=10_000.0)

    def with_return(annual):
        def patch(tl):
            return dataclasses.replace(tl, invest=InvestSpec(tl.invest.saving, np.full(tl.T, annual), np.zeros(tl.T)))
        return simulate(profile, horizon=24, patch=patch)

    down, flat = with_return(-0.30), with_return(0.0)
    months = np.arange(1, 25)
    assert np.allclose(down.investments[0], 10_000.0 * np.exp(-0.30 * months / 12))
    assert np.allclose(flat.investments, 10_000.0)
    assert np.allclose(down.cash, flat.cash)
    assert np.allclose(flat.net_worth - down.net_worth, flat.investments - down.investments)
    assert (down.net_worth < flat.net_worth).all()


def test_s5_higher_tuition_never_lowers_education_costs():
    """§5 Boundary: "Higher tuition -> all else equal, education costs do not fall". The same studies with the
    foreign fee category (higher fee per semester) never cost less in any month, and cost more in total."""
    profile = employed_profile(cash=30_000.0)
    cost = {}
    for origin in ("resident", "foreign"):
        studies = event("s", "start_studies", 3, institution_id="eth_zurich", level="master", field_id="engineering",
                        duration_semesters=4, side_income_mode="none", relocate=False, student_origin=origin)
        run = run_request(make_request(profile, node("root", [], [node("a", [studies])]), n_paths=300, horizon=36),
                          profile).by_id("root/a").run
        cost[origin] = item(run, "tuition:s"), np.median(run.net_worth[:, -1])
    assert (cost["foreign"][0] >= cost["resident"][0] - 1e-9).all()
    assert cost["foreign"][0].sum() > cost["resident"][0].sum()
    assert cost["foreign"][1] < cost["resident"][1]


@pytest.mark.parametrize("payment", [400.0, 5_000.0], ids=["monthly_400", "payment_larger_than_balance"])
def test_s5_a_loan_that_is_paid_off_never_goes_negative(payment):
    """§5 Boundary: "Loan paid off -> outstanding principal does not become negative without explanation". The
    last payment is capped at what is owed; the balance stays at 0 afterwards and payments stop."""
    profile = employed_profile(cash=30_000.0, debts=[{**DEBT, "monthly_payment_chf": payment}])
    run = simulate(profile, horizon=48)
    assert run.debt.min() >= -1e-9 and run.debt[0, -1] == pytest.approx(0.0, abs=1e-9)
    pay = item(run, "debt_payment:D1")
    previous = np.concatenate([[12_000.0], run.debt[0, :-1]])
    interest = previous * (1.06 ** (1 / 12) - 1)
    assert pay.max() <= payment + 1e-9 and pay[-1] == 0.0
    assert pay.sum() == pytest.approx(12_000.0 + interest.sum(), rel=1e-9)  # exactly principal plus interest


def test_s5_missing_input_asks_for_clarification_or_gets_a_labelled_assumption(small_profiles):
    """§5 Boundary: "Missing input -> request clarification or apply a labelled assumption". A job without an
    occupation is rejected with a message naming the parameter. A profile without answers about the home gets
    ASSUMPTION warnings, and the result lists defaults with their quality label."""
    profile = employed_profile()
    bad = node("root", [], [node("a", [event("j", "start_job", 2, city_id="zurich")])])
    with pytest.raises(RequestError, match="occupation_id") as error:
        run_request(make_request(profile, bad), profile)
    assert error.value.code == "INVALID_PARAMS"
    minimal = small_profiles["minimal"]
    assumed = [w for w in minimal.warnings if w.code == "ASSUMPTION"]
    assert assumed and all(w.message and w.category for w in assumed)
    tree = node("root", [], [node("a", [event("j", "start_job", 2, occupation_id="software_developer",
                                              city_id="zurich")])])
    result = lean_result(minimal, tree, n_paths=200, horizon=24)
    labelled = [a for a in result["assumptions"] if a["quality"] in ("config", "placeholder", "estimate")]
    assert labelled and all(a["name"] and a["origin"] for a in result["assumptions"])
    assert any("default" in a["name"] for a in labelled)


def test_s5_negative_cash_is_flagged_as_a_funding_gap():
    """§5 Boundary: "Negative cash -> flag financing need or infeasibility". A person whose spending exceeds income
    hits the credit limit: warning CREDIT_LIMIT_REACHED, a funding gap in debt and net worth, p_cash_negative
    reported, and the headline says so. An unaffordable home purchase is flagged 'infeasible'."""
    profile = employed_profile(income=600.0, cash=0.0, flexibility=0)
    result = lean_result(profile, node("root"), n_paths=300, horizon=48)
    base = result["branches"][0]
    assert "CREDIT_LIMIT_REACHED" in {w["code"] for w in result["warnings"]}
    assert base["summary"]["p_cash_negative_ever"] > 0.9 and "funding gap" in base["text"]["headline"]
    run = run_request(make_request(profile, node("root"), n_paths=300, horizon=48), profile).baseline.run
    assert run.funding_gap[:, -1].min() > 0 and np.allclose(run.debt, run.timeline.debt_balance + run.funding_gap)
    poor = employed_profile(cash=300_000.0, income=3_000.0)
    home = dict(price_chf=900_000, city_id="lausanne", property_type="apartment", rooms="3",
                down_payment_chf=250_000)
    out = run_request(make_request(poor, node("root", [event("h", "buy_home", 6, **home)]), n_paths=200,
                                   horizon=36), poor)
    assert out.by_id("root").run.status == "infeasible"


def test_s5_multiple_currencies_not_applicable_other_currencies_are_rejected(tmp_path, ledger_small, answers_small):
    """§5 Boundary: "Multiple currencies -> apply explicit exchange-rate convention". NOT APPLICABLE by design: the
    twin is CHF only, so there is no exchange rate. A ledger with another currency is rejected, both in the
    profile builder and through the API (422 PROFILE_INPUT_ERROR)."""
    from fastapi.testclient import TestClient

    from fintwin.api.app import create_app
    from fintwin.profile import ProfileInputs, build_profile
    from fintwin.profile.errors import ProfileInputError

    eur = ledger_small.read_bytes().replace(b",CHF,", b",EUR,")
    assert eur != ledger_small.read_bytes()
    path = tmp_path / "eur.csv"
    path.write_bytes(eur)
    with pytest.raises(ProfileInputError, match="only CHF"):
        build_profile(ProfileInputs.from_upload(path, answers_small))
    client = TestClient(create_app(tmp_path / "cache"))
    files = {"transactions": ("tx.csv", eur), "answers": ("answers.json", json.dumps(answers_small).encode())}
    response = client.post("/profiles/upload", files=files)
    assert response.status_code == 422 and response.json()["error"]["code"] == "PROFILE_INPUT_ERROR"


def test_s5_time_step_yearly_points_equal_the_monthly_series():
    """§5 Boundary: "Time-step change -> annual/monthly conversion is consistent". Output resolution 'year' gives
    exactly the 'month' series at the year-end months (and the last month); a yearly rate compounds from its
    monthly rate: a loan without payments grows by the annual rate in 12 months."""
    profile = employed_profile()
    tree = node("root", [], [node("a", [event("j", "start_job", 2, occupation_id="software_developer",
                                              city_id="zurich")])])
    monthly = lean_result(profile, tree, n_paths=200, horizon=40)
    yearly = scenario_result(profile, make_request(profile, tree, n_paths=200, horizon=40,
                                                   options={**LEAN, "output_resolution": "year"}))
    assert yearly["output_resolution"] == "year" and len(yearly["branches"][0]["series"]["months"]) == 4
    for b_month, b_year in zip(monthly["branches"], yearly["branches"], strict=True):
        s_month, s_year = b_month["series"], b_year["series"]
        index = [s_month["months"].index(m) for m in s_year["months"]]
        assert index == [11, 23, 35, 39]
        for name in ("cash", "investments", "debt", "net_worth", "liquid"):
            for q, values in s_year[name].items():
                assert values == [s_month[name][q][i] for i in index], (name, q)
    loan = employed_profile(cash=20_000.0, debts=[{**DEBT, "monthly_payment_chf": 0.0}])
    run = simulate(loan, horizon=13)
    assert run.debt[0, 11] == pytest.approx(12_000.0 * 1.06, rel=1e-9)  # 12 monthly steps = 1 year


# =============================================================================================================
# §6 Financial model integrity
# =============================================================================================================
def test_s6_net_pay_is_below_gross_and_tax_and_social_are_not_double_counted(monkeypatch):
    """§6 Financial model integrity: "Gross vs net income confusion. Double-counted tax or social contributions."
    A job offered at CHF 100,000 gross: the net pay of the first month is recomputed by hand from the trace
    inputs (employee rates, BVG limits, tax rate from the reference table at the wage-deflated income) and
    matches; net < gross and gross = net + social + tax once."""
    from fintwin.reference.catalog import GeoKey
    from fintwin.reference.lookup import interpolate, value_at

    monkeypatch.setattr(employment, "_hazard_for", lambda *a, **k: (0.0, []))  # weight 1: no job loss
    profile = employed_profile(cash=5_000.0)
    gross = 100_000.0
    tree = node("root", [], [node("a", [event("j", "start_job", 2, occupation_id="software_developer",
                                              city_id="zurich", known_gross_annual_salary_chf=gross)])])
    out = run_request(make_request(profile, tree, n_paths=200, horizon=24), profile).by_id("root/a")
    line = next(li for li in out.expected.line_items if li.item_id == "salary:j")
    segment = line.segments[0]
    assert segment.from_t == 2
    value = {i.name: i.value for i in segment.inputs}
    net_engine = float(line.values[2])
    social = (gross * (value["AHV/IV/EO employee rate"] + value["ALV employee rate"] + value["NBU employee rate"])
              + value["BVG employee rate (age band 25-34)"]
              * max(min(gross, value["BVG upper limit"]) - value["BVG coordination deduction"],
                    value["BVG minimum coordinated salary"]))
    month = out.run.months[2]
    geo = GeoKey("canton", "VD")
    probe = interpolate("income_tax", "effective_tax_rate", "gross_income_chf_year", 80_000.0,
                        {"household": "single"}, geo=geo)
    deflator = value_at(probe, month, "wage").uprating_factor  # table year -> this month
    rate = interpolate("income_tax", "effective_tax_rate", "gross_income_chf_year", gross / deflator,
                       {"household": "single"}, geo=geo).value
    by_hand = (gross - social - gross * rate) / 12.0
    assert value["effective tax rate at CHF 80,000 (VD, single), read at wage-deflated income"] == pytest.approx(probe.value)
    assert net_engine * 12 < gross and net_engine * 12 > 0.6 * gross
    assert net_engine == pytest.approx(by_hand, rel=0.01)  # a second deduction would cost 5-10 %
    assert net_engine * 12 + social + gross * rate == pytest.approx(gross, rel=0.01)


def test_s6_inflation_is_applied_consistently_to_indexed_items():
    """§6 Financial model integrity: "Inflation applied inconsistently". On the expected path every price-indexed
    item (rent, health insurance, groceries, transport) grows by the same price index, and an amount a user
    marks as not indexed stays flat while an indexed one follows the index."""
    profile = employed_profile()
    tree = node("root", [], [node("a", [event("c1", "recurring_change", 0, label="fixed fee", target="new_item",
                                              mode="amount", value=200, direction="out", indexed=False)]),
                             node("b", [event("c2", "recurring_change", 0, label="indexed fee", target="new_item",
                                              mode="amount", value=200, direction="out", indexed=True)])])
    out = run_request(make_request(profile, tree, n_paths=200, horizon=36), profile)
    expected = out.baseline.expected
    index = expected.run.price_index[0]
    assert index[-1] > 1.0 and index[0] == 1.0
    values = {li.item_id: li.values for li in expected.line_items}
    for item_id in ("rent", "health_insurance", "groceries", "transport"):
        assert np.allclose(values[item_id] / values[item_id][0], index, rtol=1e-9), item_id
    fixed = next(li.values for li in out.by_id("root/a").expected.line_items if li.label == "fixed fee")
    indexed = next(li.values for li in out.by_id("root/b").expected.line_items if li.label == "indexed fee")
    assert np.allclose(fixed, 200.0) and np.allclose(indexed / 200.0, index, rtol=1e-9)


def test_s6_cash_to_investment_transfer_is_not_consumption():
    """§6 Financial model integrity: "Cash-to-investment transfers treated as consumption". The saving step is a
    balance flow, not a cost: it is not part of outflow, total spending is unchanged by saving, and what is
    saved reappears as investments."""
    saver = employed_profile(cash=20_000.0, saving=500.0, buffer=1_000.0)
    spender = employed_profile(cash=20_000.0, saving=0.0, buffer=1_000.0)
    run, ref = simulate(saver, horizon=24), simulate(spender, horizon=24)
    meta = {m.item_id: m for m in run.item_meta}
    assert meta["saving"].class_ == "balance_flow" and (run.saving[:, 0] == 500).all()
    assert np.allclose(run.outflow, ref.outflow)  # same consumption
    assert np.median(run.investments[:, -1]) > 0.9 * 500 * 24  # what is saved reappears as investments
    # net worth differs from the no-saving twin only by market returns and interest, never by the 500 a month
    assert np.abs((run.net_worth - ref.net_worth)[:, 0]).max() < 0.2 * 500


def test_s6_synthetic_data_is_labelled_as_such(alexia_profile, example_result, small_profiles):
    """§6 Financial model integrity: "Synthetic data mistaken for verified Swiss population statistics". The
    dataset profile is labelled source = 'dataset' (an upload is 'upload'), and every result carries the
    disclaimer 'Simulations under stated assumptions, not forecasts or financial advice.'."""
    assert alexia_profile.source == "dataset" and small_profiles["full"].source == "upload"
    assert "not forecasts or financial advice" in example_result["disclaimer"]
    readme = (REPO_ROOT / "README.md").read_text("utf-8").lower()
    assert "synthetic" in readme


# =============================================================================================================
# §7 Uncertainty methods
# =============================================================================================================
def test_s7_percentiles_sample_counts_and_seeds_are_recorded(alexia_profile):
    """§7 Uncertainty methods: "Explain the meaning of percentiles. Document sample counts and seeds. Avoid
    implying that modelled probabilities are known real-world probabilities." The result records n_paths, seed
    and the quantile list; pK is the K-th percentile over simulated paths (checked against an independent
    run of the engine); the text speaks of simulated futures and the disclaimer says 'not forecasts'."""
    request = {**copy.deepcopy(EXAMPLE_REQUEST), "n_paths": 400, "horizon_months": 36, "seed": 3, "options": LEAN}
    result = scenario_result(alexia_profile, request)
    assert (result["n_paths"], result["seed"], result["quantiles"]) == (400, 3, [5, 25, 50, 75, 95])
    out = run_request(request, alexia_profile)
    for block in result["branches"]:
        end = out.by_id(block["branch_id"]).run.net_worth[:, -1]
        shown = block["summary"]["net_worth_end"]
        assert list(shown) == ["p5", "p25", "p50", "p75", "p95"]
        for q in (5, 25, 50, 75, 95):
            assert shown[f"p{q}"] == pytest.approx(float(np.percentile(end, q)), abs=0.01)
        assert list(shown.values()) == sorted(shown.values())
        assert block["summary"]["net_worth_end_mc_se"]["p50"] > 0  # sampling error of the percentile is shown
        assert "simulated futures" in block["text"]["headline"]
    assert "not forecasts" in result["disclaimer"]
