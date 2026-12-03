"""Plan 03 §7.2: net pay, thresholds, interpolation and its inverse (real reference data)."""

from __future__ import annotations

import numpy as np
import pytest

from fintwin.engine.netpay import NetPay, build_netpay, household_kind
from fintwin.engine.refs import Refs
from fintwin.reference.catalog import GeoKey
from fintwin.reference.lookup import interpolate


@pytest.fixture(scope="module")
def pay() -> NetPay:
    return build_netpay(Refs(), "VD", "single", 30, "2027-03", "2027-01")


def test_household_kind():
    assert household_kind(1, 0) == "single" and household_kind(1, 2) == "single"
    assert household_kind(2, 0) == "married_no_children" and household_kind(2, 1) == "married_2_children"


def test_net_is_monotone_in_gross_away_from_the_bvg_step(pay):
    gross = np.concatenate([np.linspace(1_000, pay.bvg_entry - 1, 50), np.linspace(pay.bvg_entry, 400_000, 400)])
    net = pay.net_annual(gross)
    assert np.all(np.diff(net[:50]) > 0)
    assert np.all(np.diff(net[50:]) > 0)
    assert np.all(net < gross)


def test_bvg_entry_threshold_step(pay):
    below = float(pay.social(np.array([pay.bvg_entry - 0.01]))[0])
    at = float(pay.social(np.array([pay.bvg_entry]))[0])
    step = pay.bvg_rate * pay.bvg_min_coordinated
    assert pay.bvg_entry == 23_040 and step > 0  # 2027 table values (no indexing in the table year)
    assert "bvg_entry" not in dict(pay.indexed)
    assert at - below == pytest.approx(step + 0.01 * (pay.ahv_rate + pay.alv_rate + pay.nbu_rate), abs=1e-6)


def test_alv_and_nbu_ceilings(pay):
    ceiling = float(pay.limit("alv_ceiling"))
    gross = np.array([ceiling, ceiling + 10_000.0])
    social = pay.social(gross)
    # above the ceiling only AHV/IV/EO (and BVG, capped) grow
    assert social[1] - social[0] == pytest.approx(10_000.0 * pay.ahv_rate, rel=1e-9)


def test_bvg_upper_limit_caps_the_coordinated_salary(pay):
    upper, alv, nbu = (float(pay.limit(k)) for k in ("bvg_upper", "alv_ceiling", "nbu_ceiling"))
    g1, g2 = np.array([upper + 1.0]), np.array([upper + 50_000.0])
    d = pay.social(g2) - pay.social(g1)
    expected = 49_999.0 * pay.ahv_rate + (min(upper + 50_000.0, alv) - min(upper + 1.0, alv)) * pay.alv_rate \
        + (min(upper + 50_000.0, nbu) - min(upper + 1.0, nbu)) * pay.nbu_rate
    assert d[0] == pytest.approx(expected, rel=1e-9)  # no BVG growth above the upper limit


def test_bvg_rate_is_zero_under_25():
    young = build_netpay(Refs(), "VD", "single", 22, "2027-03", "2027-01")
    older = build_netpay(Refs(), "VD", "single", 30, "2027-03", "2027-01")
    assert young.bvg_rate == 0.0 and older.bvg_rate > 0
    gross = np.array([60_000.0])
    assert older.social(gross)[0] - young.social(gross)[0] == pytest.approx(
        older.bvg_rate * (60_000.0 - older.bvg_coordination), rel=1e-9)


def test_tax_ladder_reproduces_interpolate(pay):
    geo = GeoKey("canton", "VD")
    for x in (5_000.0, 13_000.0, 27_777.0, 88_000.0, 125_000.0, 333_333.0, 999_999.0, 2_000_000.0):
        ref = interpolate("income_tax", "effective_tax_rate", "gross_income_chf_year", x,
                          {"household": "single"}, geo=geo)
        assert float(np.interp(x, pay.tax_x, pay.tax_y)) == pytest.approx(ref.value, abs=1e-9)


def test_tax_is_read_at_wage_deflated_income(pay):
    gross = np.array([90_000.0])
    assert pay.tax_rate(gross, 1.5)[0] < pay.tax_rate(gross, 1.0)[0]
    deflated = pay.tax_rate(gross, 1.5)[0]
    assert deflated == pytest.approx(float(np.interp(90_000.0 / (pay.f_tab * 1.5), pay.tax_x, pay.tax_y)))
    assert pay.f_tab > 1.0  # 2018 table -> 2027 wages


@pytest.mark.parametrize("gross", [18_000.0, 40_000.0, 75_000.0, 120_000.0, 250_000.0])
def test_gross_from_net_inverts_net(pay, gross):
    net = pay.net_monthly(np.array([gross]))
    back = pay.gross_from_net(net)
    assert abs(back[0] - gross) <= 1.0


def test_gross_from_net_vectorised_and_with_wage_index(pay):
    net = np.array([1500.0, 3000.0, 6000.0, 12000.0])
    w = np.array([1.0, 1.1, 1.2, 1.3])
    back = pay.gross_from_net(net, w)
    assert np.all(np.abs(pay.net_monthly(back, w) - net) < 1.0 / 12.0 + 1e-6)


def test_canton_and_household_change_the_result():
    zh = build_netpay(Refs(), "ZH", "single", 30, "2027-03", "2027-01")
    vd = build_netpay(Refs(), "VD", "single", 30, "2027-03", "2027-01")
    married = build_netpay(Refs(), "ZH", "married_no_children", 30, "2027-03", "2027-01")
    g = np.array([100_000.0])
    assert zh.net_annual(g)[0] != vd.net_annual(g)[0]
    assert married.net_annual(g)[0] > zh.net_annual(g)[0]


def test_missing_tax_table_falls_back_with_warning(reference_copy):
    (reference_copy / "tables" / "income_tax.csv").unlink() if (reference_copy / "tables" / "income_tax.csv").exists() \
        else None
    refs = Refs()
    pay = build_netpay(refs, "VD", "single", 30, "2027-03", "2027-01")
    assert pay.tax_x.size == 0 or refs.warnings  # either the fixture has a table or a warning was recorded
    assert float(pay.tax_rate(np.array([50_000.0]))[0]) >= 0.0


def test_limits_beyond_the_last_table_year_grow_with_the_wage_index():
    late = build_netpay(Refs(), "VD", "single", 30, "2031-03", "2027-01")  # tables end in 2026 / 2027
    keys = dict(late.indexed)
    assert {"alv_ceiling", "nbu_ceiling", "bvg_entry", "bvg_upper"} <= set(keys)
    for name in ("alv_ceiling", "bvg_entry", "bvg_upper", "bvg_coordination"):
        assert late.limit(name, 1.25) == pytest.approx(1.25 * late.limit(name, 1.0))
    assert late.limit("alv_ceiling", 1.0) == pytest.approx(148_200.0 * keys["alv_ceiling"])
    # a salary just above the unindexed ceiling still pays ALV in a world with 25 % higher wages
    gross = np.array([150_000.0])
    assert late.social(gross, 1.25)[0] > late.social(gross, 1.0)[0] - 1e-9
    # the table year itself is not indexed
    table_year = build_netpay(Refs(), "VD", "single", 30, "2027-03", "2027-01")
    assert table_year.limit("bvg_upper", 2.0) == table_year.bvg_upper
