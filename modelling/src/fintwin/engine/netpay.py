"""Net pay of a job and its inverse (plan 03 §7.2).

::

    social  = G·ahv + min(G, alv_ceiling)·alv
            + bvg_rate(age)·max(min(G, bvg_upper) − coordination, bvg_min_coordinated)   if G ≥ entry threshold
            + min(G, nbu_ceiling)·nbu
    tax     = G · effective_tax_rate(G / W_tab, canton, household)
    net_monthly = (G − social − tax) / 12

``W_tab`` is the wage growth from the tax table's period to the path's month: the rate is read at the income
deflated to the table year (cantons compensate cold progression), so the 2018 ESTV rates stay usable.
The ceilings and thresholds (ALV, NBU, BVG) of a year after the last table year are the last table value
uprated to ``start_month`` and then grown with the path's wage index (plan 03 §7.2, stated approximation).
"""

from __future__ import annotations

import functools
from dataclasses import dataclass

import numpy as np

from fintwin.engine.config import load_engine_config
from fintwin.engine.months import month_index
from fintwin.engine.refs import Refs
from fintwin.engine.trace import TraceInput, ref_input
from fintwin.reference import catalog
from fintwin.reference.catalog import GeoKey, ReferenceMissing
from fintwin.reference.lookup import RefValue, interpolate, value_at

TAX_PROBE_CHF = 80_000.0


@dataclass(frozen=True)
class NetPay:
    """Net-pay function for one (canton, household, BVG age band, year); all arrays are read-only."""

    canton: str
    household: str
    year: int
    ahv_rate: float
    alv_rate: float
    alv_ceiling: float
    nbu_rate: float
    nbu_ceiling: float
    bvg_rate: float
    bvg_entry: float
    bvg_coordination: float
    bvg_upper: float
    bvg_min_coordinated: float
    tax_x: np.ndarray
    tax_y: np.ndarray
    f_tab: float
    inputs: tuple[TraceInput, ...] = ()
    #: (limit name, uprating to start_month) of the limits that have no table value for this year and grow
    #: with the path's wage index
    indexed: tuple[tuple[str, float], ...] = ()

    def limit(self, name: str, wage_index: np.ndarray | float = 1.0) -> np.ndarray | float:
        """A ceiling/threshold (``alv_ceiling``, ``nbu_ceiling``, ``bvg_entry``, ``bvg_coordination``,
        ``bvg_upper``, ``bvg_min_coordinated``) in the path's wage level."""
        value = getattr(self, name)
        for key, base in self.indexed:
            if key == name:
                return value * base * wage_index
        return value

    def social(self, gross: np.ndarray, wage_index: np.ndarray | float = 1.0) -> np.ndarray:
        """Employee social contributions per year (CHF) for annual gross ``gross``."""
        gross = np.asarray(gross, dtype=float)
        coordinated = np.maximum(np.minimum(gross, self.limit("bvg_upper", wage_index))
                                 - self.limit("bvg_coordination", wage_index),
                                 self.limit("bvg_min_coordinated", wage_index))
        bvg = np.where(gross >= self.limit("bvg_entry", wage_index), self.bvg_rate * coordinated, 0.0)
        return (gross * self.ahv_rate + np.minimum(gross, self.limit("alv_ceiling", wage_index)) * self.alv_rate
                + bvg + np.minimum(gross, self.limit("nbu_ceiling", wage_index)) * self.nbu_rate)

    def tax_rate(self, gross: np.ndarray, wage_index: np.ndarray | float = 1.0) -> np.ndarray:
        """Effective tax rate at ``gross`` deflated by ``f_tab × wage_index`` (path index since start)."""
        gross = np.asarray(gross, dtype=float)
        if self.tax_x.size == 0:
            return np.zeros_like(gross)
        return np.interp(gross / (self.f_tab * wage_index), self.tax_x, self.tax_y)

    def tax(self, gross: np.ndarray, wage_index: np.ndarray | float = 1.0) -> np.ndarray:
        gross = np.asarray(gross, dtype=float)
        return gross * self.tax_rate(gross, wage_index)

    def net_annual(self, gross: np.ndarray, wage_index: np.ndarray | float = 1.0) -> np.ndarray:
        gross = np.asarray(gross, dtype=float)
        return gross - self.social(gross, wage_index) - self.tax(gross, wage_index)

    def net_monthly(self, gross: np.ndarray, wage_index: np.ndarray | float = 1.0) -> np.ndarray:
        return self.net_annual(gross, wage_index) / 12.0

    def gross_from_net(self, net_monthly: np.ndarray | float, wage_index: np.ndarray | float = 1.0,
                       ) -> np.ndarray:
        """Annual gross G with ``net_monthly(G) ≈ net_monthly`` (bisection on [0, max], tolerance CHF 1/year)."""
        cfg = load_engine_config()
        target = np.asarray(net_monthly, dtype=float) * 12.0
        hi = np.full(target.shape, float(cfg["gross_from_net_max_chf"]))
        lo = np.zeros(target.shape)
        tol = float(cfg["gross_from_net_tolerance_chf"])
        for _ in range(64):
            mid = 0.5 * (lo + hi)
            below = self.net_annual(mid, wage_index) < target
            lo = np.where(below, mid, lo)
            hi = np.where(below, hi, mid)
            if float(np.max(hi - lo)) <= tol / 8.0:
                break
        return 0.5 * (lo + hi)


# --------------------------------------------------------------------------------------------
# construction from reference data
# --------------------------------------------------------------------------------------------

@catalog.register_cache
@functools.lru_cache(maxsize=256)
def _tax_ladder(directory: str, canton: str, household: str, step: float, top: float, month: str
                ) -> tuple[np.ndarray, np.ndarray, RefValue | None, float, tuple[tuple[str, str], ...]]:
    """Effective-tax-rate ladder (xs, ys), the probe value (for the trace), the table-year → ``month`` wage
    factor and the reference warnings. Knots of the source lie on the ladder, so linear interpolation of the
    ladder reproduces ``interpolate`` exactly."""
    geo = GeoKey("canton", canton)
    xs = np.unique(np.concatenate([np.arange(0.0, 500_000.0 + step, step), [750_000.0, top]]))
    warns: set[tuple[str, str]] = set()
    ys = []
    try:
        for x in xs:
            ref = interpolate("income_tax", "effective_tax_rate", "gross_income_chf_year", float(x),
                              {"household": household}, geo=geo)
            warns.update(ref.warnings)
            ys.append(ref.value)
        probe = interpolate("income_tax", "effective_tax_rate", "gross_income_chf_year", TAX_PROBE_CHF,
                            {"household": household}, geo=geo)
    except ReferenceMissing as exc:
        return np.array([]), np.array([]), None, 1.0, (("REFERENCE_MISSING", str(exc)),)
    uprated = value_at(probe, month, "wage")
    warns.update(uprated.warnings)
    return xs, np.array(ys), probe, uprated.uprating_factor, tuple(sorted(warns))


def household_kind(adults: int, children: int) -> str:
    """Tax household (plan 03 §7.2): single / married without children / married with 2 children."""
    if adults <= 1:
        return "single"
    return "married_no_children" if children == 0 else "married_2_children"


def bvg_band(age: int) -> str:
    for lo, hi, label in load_engine_config()["bvg_age_bands"]:
        if lo <= age <= hi:
            return label
    return "55-65"


def build_netpay(refs: Refs, canton: str, household: str, age: int, month: str, start_month: str) -> NetPay:
    """Look up everything for net pay in ``month`` (year-specific limits) for a person aged ``age``."""
    cfg = load_engine_config()
    year = month_index(month) // 12
    period = str(year)
    inputs: list[TraceInput] = []

    indexed: list[tuple[str, float]] = []

    def social(contribution: str, band: str, metric: str, stat: str, label: str, limit: str | None = None
               ) -> float:
        ref = refs.lookup("social_contributions", metric, stat,
                          {"contribution": contribution, "age_band": band}, period=period)
        if ref is None:
            return 0.0
        inputs.append(ref_input(label, ref))
        if limit is not None and ref.period.isdigit() and int(ref.period) < year:
            up = refs.uprate(ref, start_month, "wage")  # table year -> start_month, then the path's index
            indexed.append((limit, up.uprating_factor))
            inputs.append(TraceInput(f"{label}: grows with your wage index after {ref.period}",
                                     up.uprating_factor, "ratio", "reference", ref.source_id, ref.fallback_level,
                                     ref.quality))
        return ref.value

    band = bvg_band(age)
    ahv = social("ahv_iv_eo", "all", "employee_rate", "rate", "AHV/IV/EO employee rate")
    alv = social("alv", "all", "employee_rate", "rate", "ALV employee rate")
    alv_ceiling = social("alv", "all", "ceiling_chf_year", "value", "ALV salary ceiling", "alv_ceiling")
    nbu = social("nbu", "all", "employee_rate", "rate", "NBU employee rate")
    nbu_ceiling = social("nbu", "all", "ceiling_chf_year", "value", "NBU salary ceiling", "nbu_ceiling")
    bvg_rate = social("bvg_savings", band, "employee_rate", "rate", f"BVG employee rate (age band {band})")
    entry = social("bvg_savings", "all", "entry_threshold_chf_year", "value", "BVG entry threshold", "bvg_entry")
    coord = social("bvg_savings", "all", "coordination_deduction_chf_year", "value", "BVG coordination deduction", "bvg_coordination")
    upper = social("bvg_savings", "all", "bvg_upper_limit_chf_year", "value", "BVG upper limit", "bvg_upper")
    minc = social("bvg_savings", "all", "bvg_min_coordinated_salary_chf_year", "value",
                  "BVG minimum coordinated salary", "bvg_min_coordinated")
    xs, ys, probe, f_tab, warns = _tax_ladder(
        str(catalog.reference_dir()), canton, household, float(cfg["tax_ladder_step_chf"]),
        float(cfg["tax_ladder_max_chf"]), start_month)
    for code, message in warns:
        refs.warn(code, message)
    if probe is not None:
        inputs.append(ref_input(f"effective tax rate at CHF 80,000 ({canton}, {household}), read at "
                                f"wage-deflated income", probe, unit="fraction"))
    return NetPay(
        canton=canton, household=household, year=year, ahv_rate=ahv, alv_rate=alv,
        alv_ceiling=alv_ceiling if alv_ceiling > 0 else float("inf"), nbu_rate=nbu,
        nbu_ceiling=nbu_ceiling if nbu_ceiling > 0 else float("inf"), bvg_rate=bvg_rate,
        bvg_entry=entry if entry > 0 else float("inf"), bvg_coordination=coord, bvg_upper=upper if upper > 0
        else float("inf"), bvg_min_coordinated=minc, tax_x=xs, tax_y=ys, f_tab=f_tab, inputs=tuple(inputs),
        indexed=tuple(indexed),
    )
