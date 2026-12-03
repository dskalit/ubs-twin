"""``buy_home`` (plan 03 §4.6): schedule, items, balances, checks, infeasible status, warnings and traces."""

from __future__ import annotations

import numpy as np
import pytest
from engine_helpers import compile_tree, employed_profile, event, make_request, node

from fintwin.analysis.assemble import scenario_result
from fintwin.engine.errors import RequestError, ScenarioError
from fintwin.engine.run import run_request
from fintwin.reference.lookup import lookup

HOME = dict(price_chf=650_000, city_id="lausanne", property_type="apartment", rooms="3",
            down_payment_chf=150_000)


def home_tree(offset=6, **over):
    return node("root", [event("h", "buy_home", offset, **{**HOME, **over})])


@pytest.fixture(scope="module")
def rich():
    return employed_profile(cash=200_000.0, income=9_000.0)


@pytest.fixture(scope="module")
def run_ok(rich):
    return run_request(make_request(rich, home_tree(), horizon=240, n_paths=300), rich).by_id("root")


def rule(rule_id, canton="VD"):
    return lookup("rules", "value", ("value", "rate"), {"rule_id": rule_id, "scope": "CH"}, period="2027").value


def test_mortgage_schedule_follows_the_rules(rich):
    tl = compile_tree(rich, home_tree(), horizon=240)[0]
    home = tl.home
    p0 = 500_000.0
    rate = lookup("mortgage_rates", "rate", ("mean", "median"), {"product": "fixed_10y"}, period="2027-07").value
    assert home.rate_annual == pytest.approx(rate) and home.product == "fixed_10y"
    assert home.amortise_months == 180 and home.amortisation_monthly == pytest.approx((p0 - rule("mortgage_amortise_to_share") * 650_000) / 180)
    assert home.mortgage[5] == 0 and home.mortgage[6] == pytest.approx(p0 - home.amortisation_monthly)
    assert home.mortgage[6 + 179] == pytest.approx(rule("mortgage_amortise_to_share") * 650_000)  # amortised to 2/3 after 15 years ...
    assert home.mortgage[-1] == pytest.approx(rule("mortgage_amortise_to_share") * 650_000)  # ... and not further
    interest = tl.items["mortgage_interest:h"].amounts
    r_m = (1 + rate) ** (1 / 12) - 1
    assert interest[6] == pytest.approx(r_m * p0) and interest[7] == pytest.approx(r_m * home.mortgage[6])
    assert interest[5] == 0
    maint = tl.items["home_maintenance:h"]
    assert maint.amounts[6] == pytest.approx(650_000 * rule("home_maintenance_rate") / 12)
    assert maint.index == "price" and maint.index_base_t == 6


def test_products_use_their_own_rates(rich):
    rates = {}
    for product in ("saron", "fixed_5y", "fixed_10y"):
        tl = compile_tree(rich, home_tree(mortgage_product=product), horizon=24)[0]
        rates[product] = tl.home.rate_annual
        want = lookup("mortgage_rates", "rate", ("mean", "median"), {"product": product}, period="2027-07")
        assert tl.home.rate_annual == pytest.approx(want.value)
        seg = tl.items["mortgage_interest:h"].trace_segments()[0]
        assert any(i.source_id == want.source_id and i.origin == "reference" for i in seg.inputs)
    assert len(set(rates.values())) == 3


def test_rent_stops_and_context_moves_to_the_home(rich):
    tl = compile_tree(rich, home_tree(), horizon=24)[0]
    assert tl.items["rent"].active[:6].all() and not tl.items["rent"].active[6:].any()
    assert tl.contexts[6].city_id == "lausanne" and tl.contexts[6].housing_rooms == "3"
    assert "moving_cost:h" in tl.items and tl.items["moving_cost:h"].amounts[6] > 0
    down = tl.items["down_payment:h"]
    assert down.amounts[6] == 150_000 and down.no_cut and down.class_ == "balance_flow"
    assert [e.template for e in tl.events] == ["buy_home"]


def test_balances_home_value_follows_prices_and_mortgage_is_debt(run_ok):
    run, tl = run_ok.run, run_ok.timeline
    assert (run.home_value[:, :6] == 0).all() and (run.home_value[:, 6] == 650_000).all()
    growth = run.home_value[:, 7:] / run.home_value[:, 6:-1]
    assert np.allclose(growth, run.price_index[:, 7:] / run.price_index[:, 6:-1])
    assert np.allclose(run.debt[:, 6] - run.debt[:, 5], tl.home.mortgage[6] + run.unfunded[:, 6])
    assert np.array_equal(run.net_worth, run.cash + run.investments + run.home_value - run.debt)
    assert run.net_worth[:, 5].mean() == pytest.approx(run.net_worth[:, 6].mean(), rel=0.05)  # buying is not a gain


def test_cash_identity_and_down_payment_flow(run_ok):
    run = run_ok.run
    previous = np.concatenate([np.full((run.n_paths, 1), 200_000.0), run.cash[:, :-1]], axis=1)
    residual = run.cash - previous - (run.inflow - run.outflow + run.unfunded - run.saving + run.interest)
    assert np.abs(residual).max() < 1e-7
    k = run.item_ids.index("down_payment:h")
    assert run.item_means[k, 6] == 150_000 and run.item_means[k, 7] == 0


def test_feasible_purchase_reports_the_checks(run_ok):
    assert run_ok.run.status == "ok"
    text = " ".join(run_ok.run.messages)
    assert "Equity check passed" in text and "Affordability check passed" in text
    assert "too low in 0% of the simulated futures" in text
    assert "DOWN_PAYMENT_CASH_SHORT" not in {c for c, _ in run_ok.run.warnings}


def test_low_equity_is_infeasible_but_still_simulated(rich):
    out = run_request(make_request(rich, home_tree(down_payment_chf=40_000), horizon=60, n_paths=200), rich)
    run = out.by_id("root").run
    text = " ".join(run.messages)
    assert run.status == "infeasible"
    assert "Equity check failed" in text and "at least 20%" in text and "at least 10%" in text
    assert np.isfinite(run.net_worth).all() and (run.home_value[:, 6] == 650_000).all()
    assert out.baseline.run.status == "ok"


def test_unaffordable_purchase_names_the_cost_and_the_limit():
    poor = employed_profile(cash=300_000.0, income=3_000.0)
    out = run_request(make_request(poor, home_tree(price_chf=900_000, down_payment_chf=250_000), horizon=36,
                                   n_paths=200), poor)
    run = out.by_id("root").run
    assert run.status == "infeasible"
    assert any("Affordability check failed" in m and "at most 33%" in m for m in run.messages)


def test_share_of_paths_without_cash_is_reported():
    profile = employed_profile(cash=20_000.0, income=9_000.0)
    out = run_request(make_request(profile, home_tree(), horizon=36, n_paths=300), profile)
    run = out.by_id("root").run
    assert run.status == "infeasible" and any("Cash check failed" in m for m in run.messages)
    assert any("too low in 100% of the simulated futures" in m for m in run.messages)
    assert "DOWN_PAYMENT_CASH_SHORT" in {c for c, _ in run.warnings}
    # the missing cash is financed by overdraft / funding gap and never turns into a gain
    assert np.isfinite(run.net_worth).all() and (run.unfunded[:, 6] > 0).all()


def test_down_payment_does_not_cut_flexible_spending():
    profile = employed_profile(cash=20_000.0, income=9_000.0, flexibility=30)
    out = run_request(make_request(profile, home_tree(), horizon=24, n_paths=200), profile)
    run = out.by_id("root").run
    leisure = run.item_ids.index("leisure")
    assert run.item_means[leisure, 6] == pytest.approx(run.item_means[leisure, 5], rel=0.35)
    assert run.item_means[leisure, 6] > 0


def test_expected_path_traces_have_sources_and_formulas(rich):
    out = run_request(make_request(rich, home_tree(), horizon=36, n_paths=200), rich)
    items = {li.item_id: li for li in out.by_id("root").expected.line_items}
    for item_id in ("mortgage_interest:h", "mortgage_amortisation:h", "home_maintenance:h", "down_payment:h"):
        seg = items[item_id].segments[0]
        assert seg.formula and any(i.source_id for i in seg.inputs) or item_id == "down_payment:h"
    interest = items["mortgage_interest:h"].segments[0]
    assert any(i.source_id == "snb_mortgage_rates_2026" for i in interest.inputs)
    assert any(i.source_id == "finma_aufsichtsmitteilung_02_2025" for i in items["home_maintenance:h"].segments[0].inputs)
    assert items["down_payment:h"].segments[0].inputs[0].origin == "user"
    assert items["mortgage_interest:h"].values[5] == 0 and items["mortgage_interest:h"].values[6] > 0


def test_placeholders_and_not_included_are_assumptions(rich):
    tl = compile_tree(rich, home_tree(price_chf=100_000, down_payment_chf=30_000), horizon=24)[0]
    names = {a.name for a in tl.assumptions}
    assert "purchase costs (notary, land register)" in names
    assert any(n.startswith("typical living area") for n in names)
    assert {a.quality for a in tl.assumptions} == {"placeholder"}


def test_price_far_from_reference_warns_and_a_normal_price_does_not(rich):
    cheap = compile_tree(rich, home_tree(price_chf=100_000, down_payment_chf=30_000), horizon=24)[0]
    assert "HOME_PRICE_FAR_FROM_REFERENCE" in {c for c, _ in cheap.warnings}
    msg = next(m for c, m in cheap.warnings if c == "HOME_PRICE_FAR_FROM_REFERENCE")
    assert "per m2" in msg and "neho_lookmove_preise_2026" in msg
    normal = compile_tree(rich, home_tree(), horizon=24)[0]
    assert "HOME_PRICE_FAR_FROM_REFERENCE" not in {c for c, _ in normal.warnings}
    dear = compile_tree(rich, home_tree(city_id="zurich", price_chf=3_000_000, down_payment_chf=900_000),
                        horizon=24)[0]
    assert "HOME_PRICE_FAR_FROM_REFERENCE" in {c for c, _ in dear.warnings}


def test_no_mortgage_when_paid_in_full(rich):
    tl = compile_tree(rich, home_tree(down_payment_chf=650_000), horizon=24)[0]
    assert tl.home.mortgage.max() == 0
    assert "mortgage_interest:h" not in tl.items and "mortgage_amortisation:h" not in tl.items
    assert "home_maintenance:h" in tl.items


@pytest.mark.parametrize("over, fragment", [
    ({"down_payment_chf": 700_000}, "cannot be more than the price"),
    ({"price_chf": 10_000}, "at least 50000"),
    ({"city_id": "atlantis"}, "city_id"),
    ({"rooms": "9"}, "rooms"),
    ({"mortgage_product": "libor"}, "mortgage_product"),
    ({"property_type": "castle"}, "property_type"),
])
def test_invalid_params_are_request_errors(rich, over, fragment):
    with pytest.raises(RequestError, match=fragment) as err:
        compile_tree(rich, home_tree(**over))
    assert err.value.code == "INVALID_PARAMS"


def test_only_one_home_per_branch(rich):
    tree = node("root", [event("a", "buy_home", 3, **HOME), event("b", "buy_home", 9, **HOME)])
    with pytest.raises(ScenarioError, match="only one home purchase"):
        compile_tree(rich, tree)


def test_result_shows_status_messages_and_assumptions(rich):
    result = scenario_result(rich, make_request(rich, home_tree(down_payment_chf=40_000), horizon=48, n_paths=200),
                             analysis_n_paths=200)
    branch = next(b for b in result["branches"] if b["branch_id"] == "root")
    assert branch["status"] == "infeasible" and any("Equity check failed" in m for m in branch["messages"])
    assert any(a["name"].startswith("purchase costs") for a in result["assumptions"])
    assert next(b for b in result["branches"] if b["is_baseline"])["status"] == "ok"
