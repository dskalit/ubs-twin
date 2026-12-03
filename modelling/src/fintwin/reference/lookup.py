"""Lookups with fallbacks, distributions from quantiles, interpolation, uprating (plan 02 §6, §7).

Fallback rules: geography ``city -> canton -> region -> country`` comes first; at each level an
exact key value beats ``all``, then the ``stat`` preference order decides, then the latest period
<= the requested one, else the earliest later period (flagged; default: latest).
"""

from __future__ import annotations

import math
import warnings
from collections.abc import Sequence
from dataclasses import dataclass, replace

import pandas as pd

from fintwin.reference import catalog
from fintwin.reference.catalog import (
    GeoKey,
    ReferenceMissing,
    geo_chain,
    resolve_city,
)
from fintwin.reference.tables import (
    LONG_RUN,
    WILDCARD,
    load_table,
    period_sort_key,
    worst_quality,
)

__all__ = [
    "GeoKey", "LogNormalRef", "RefValue", "ReferenceMissing", "ReferenceWarning", "distribution",
    "interpolate", "lookup", "needs_fallback_warning", "resolve_city", "value_at",
]

#: log-normal sigma from the interquartile range: (ln p75 - ln p25) / (2 * z_0.75)
IQR_TO_SIGMA = 1.349
#: log-normal sigma from p10/p90: (ln p90 - ln p10) / (2 * z_0.90)
P10_P90_TO_SIGMA = 2.563
INTERPOLATE_STATS = ("value", "rate", "mean", "median")
UPRATING_SERIES = {"cpi": "cpi_inflation", "wage": "nominal_wage_growth"}


class ReferenceWarning(UserWarning):
    """Warning raised through :mod:`warnings`; ``code`` is the plan-02 warning code
    (``REFERENCE_MISSING``). Collect with ``warnings.catch_warnings(record=True)``."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code


@dataclass(frozen=True)
class RefValue:
    """A resolved reference value with everything needed for a trace or citation."""

    value: float
    unit: str
    table: str
    metric: str
    stat: str
    period: str
    source_id: str
    quality: str
    fallback_level: str  # exact | city | canton | region | country | wildcard
    resolved_keys: dict[str, str]
    uprating_factor: float = 1.0


@dataclass(frozen=True)
class LogNormalRef:
    """Log-normal ``ln X ~ N(mu, sigma)`` built from quantiles (plan 02 §6.1)."""

    mu: float
    sigma: float
    refs: tuple[RefValue, ...]
    quality: str
    spread_sourced: bool
    note: str

    @property
    def median(self) -> float:
        return math.exp(self.mu)


def needs_fallback_warning(ref: RefValue, requested: GeoKey | None = None) -> bool:
    """True when the value came from a coarser geography than requested or via the ``all``
    wildcard: callers add a ``REFERENCE_FALLBACK`` warning (plan 02 §6)."""
    if ref.fallback_level == "wildcard" or "period" in ref.resolved_keys:
        return True
    if requested is None:
        return False
    return ref.fallback_level not in ("exact", requested.level)


# --------------------------------------------------------------------------------------------
# core resolution
# --------------------------------------------------------------------------------------------

def _geo_columns(df: pd.DataFrame) -> bool:
    return "geo_level" in df.columns and "geo_code" in df.columns


def _non_geo_keys(df: pd.DataFrame) -> list[str]:
    n_std = 8
    return [c for c in df.columns[:-n_std] if c not in ("geo_level", "geo_code")]


def _norm_stats(stat: str | Sequence[str]) -> list[str]:
    return [stat] if isinstance(stat, str) else list(stat)


def _match_keys(rows: pd.DataFrame, key_cols: list[str], keys: dict[str, str]) -> pd.DataFrame:
    """Rows whose key columns equal the request or ``all``; adds ``_wild`` = number of wildcards."""
    if rows.empty:
        return rows.assign(_wild=pd.Series(dtype=int))
    mask = pd.Series(True, index=rows.index)
    wild = pd.Series(0, index=rows.index)
    for col in key_cols:
        want = str(keys[col]) if col in keys else WILDCARD
        exact = rows[col] == want
        is_all = rows[col] == WILDCARD
        mask &= exact | is_all
        wild += (~exact & is_all).astype(int)
    return rows[mask].assign(_wild=wild[mask])


def _pick_period(rows: pd.DataFrame, period: str | None) -> pd.DataFrame:
    """Keep rows of the period resolved from the request; empty if none qualifies."""
    if rows.empty:
        return rows
    if period == LONG_RUN:
        return rows[rows["period"] == LONG_RUN]
    keyed = rows.assign(_pk=rows["period"].map(period_sort_key))
    dated = keyed[keyed["_pk"].notna()]
    if period is not None:
        limit = period_sort_key(period)
        if limit is None:
            raise ValueError(f"invalid period {period!r}; use YYYY, YYYY-MM or 'long_run'")
        earlier = dated[dated["_pk"].map(lambda k: k <= limit)]
        if earlier.empty and not dated.empty:  # nothing at or before the request: earliest later period
            first = min(dated["_pk"])
            return dated[dated["_pk"] == first].drop(columns="_pk")
        dated = earlier
    if dated.empty:
        return rows[rows["period"] == LONG_RUN]
    best = max(dated["_pk"])
    return dated[dated["_pk"] == best].drop(columns="_pk")


def _best_row(rows: pd.DataFrame) -> pd.Series:
    """Deterministic pick among equally preferred rows (fewest wildcards first)."""
    key_cols = [c for c in rows.columns if c not in ("_wild", "_rank", "value", "notes")]
    return rows.sort_values(["_wild", *key_cols], kind="mergesort").iloc[0]


def _resolve(
    table: str,
    metric: str,
    stats: list[str],
    keys: dict[str, str],
    chain: list[GeoKey] | None,
    period: str | None,
    only_level: str | None = None,
    requested: GeoKey | None = None,
) -> RefValue | None:
    df = load_table(table)
    key_cols = _non_geo_keys(df)
    unknown = set(keys) - set(key_cols) - {"geo_level", "geo_code"}
    if unknown:
        raise ValueError(f"table {table!r} has no key column(s) {sorted(unknown)}; keys are {key_cols}")
    df = df[df["metric"] == metric]
    has_geo = _geo_columns(df)
    levels: list[GeoKey | None] = (chain or [GeoKey("country", catalog.DEFAULT_COUNTRY)]) if has_geo else [None]
    for place in levels:
        if place is not None and only_level is not None and place.level != only_level:
            continue
        at_level = df if place is None else df[(df["geo_level"] == place.level) & (df["geo_code"] == place.code)]
        hit = _best_at_level(at_level, key_cols, stats, keys, period)
        if hit is not None:
            ref = _to_ref(table, hit, key_cols, keys, place, requested or (chain[0] if chain else None))
            return _flag_later_period(ref, period)
    return None


def _flag_later_period(ref: RefValue, period: str | None) -> RefValue:
    """If the value's period is later than the requested one (nothing earlier existed), record the
    period used in ``resolved_keys["period"]`` and warn ``REFERENCE_FALLBACK`` (plan 02 §6)."""
    limit = period_sort_key(period) if period else None
    used = period_sort_key(ref.period)
    if limit is None or used is None or used <= limit:
        return ref
    warnings.warn(
        ReferenceWarning(
            "REFERENCE_FALLBACK",
            f"{ref.table}.{ref.metric}: no value for period <= {period}; using the earliest later period {ref.period}",
        ),
        stacklevel=4,
    )
    return replace(ref, resolved_keys={**ref.resolved_keys, "period": ref.period})


def _best_at_level(rows: pd.DataFrame, key_cols: list[str], stats: list[str], keys: dict[str, str],
                   period: str | None) -> pd.Series | None:
    """Preference at one geography level: fewest ``all`` wildcards, then stat order, then latest period."""
    matched = _match_keys(rows[rows["stat"].isin(stats)], key_cols, keys)
    if matched.empty:
        return None
    matched = matched.assign(_rank=matched["stat"].map(stats.index))
    for _, group in matched.groupby(["_wild", "_rank"], sort=True):
        chosen = _pick_period(group, period)
        if not chosen.empty:
            return _best_row(chosen)
    return None


def _to_ref(table: str, row: pd.Series, key_cols: list[str], keys: dict[str, str], place: GeoKey | None,
            requested: GeoKey | None) -> RefValue:
    resolved = {c: str(row[c]) for c in key_cols}
    wildcard = any(v == WILDCARD and str(keys.get(c)) != WILDCARD for c, v in resolved.items())
    if place is None:
        level = "wildcard" if wildcard else "exact"
    else:
        resolved["geo_level"], resolved["geo_code"] = place.level, place.code
        coarser = requested is not None and place.level != requested.level
        level = place.level if coarser else ("wildcard" if wildcard else place.level)
    return RefValue(
        value=float(row["value"]), unit=row["unit"], table=table, metric=row["metric"],
        stat=row["stat"], period=row["period"], source_id=row["source_id"], quality=row["quality"],
        fallback_level=level, resolved_keys=resolved,
    )


def lookup(
    table: str,
    metric: str,
    stat: str | Sequence[str],
    keys: dict[str, str],
    geo: GeoKey | None = None,
    period: str | None = None,
) -> RefValue:
    """Resolve one value. Raises :class:`ReferenceMissing` if nothing resolves.

    ``keys`` are the table's non-geographic key columns (missing ones only match ``all``);
    ``geo`` selects the geography chain (default: country CH); ``period`` is ``YYYY``,
    ``YYYY-MM`` or ``long_run`` (default: latest available).
    """
    chain = geo_chain(geo) if geo is not None else None
    ref = _resolve(table, metric, _norm_stats(stat), keys, chain, period, requested=geo)
    if ref is None:
        raise ReferenceMissing(
            f"no value for {table}.{metric} stat={stat} keys={keys} geo={geo} period={period}"
        )
    return ref


# --------------------------------------------------------------------------------------------
# distribution (plan 02 §6.1)
# --------------------------------------------------------------------------------------------

def distribution(
    table: str, metric: str, keys: dict[str, str], geo: GeoKey | None = None
) -> LogNormalRef:
    """Log-normal from quantiles: ``mu = ln(median)``, ``sigma = (ln p75 - ln p25)/1.349`` or
    ``(ln p90 - ln p10)/2.563``, else ``default_log_sd`` (spread not sourced).

    The median fixes the geography level; the spread quantiles are taken at the same level.
    Raises :class:`ReferenceMissing` if there is no (positive) median.
    """
    chain = geo_chain(geo) if geo is not None else None
    median = _resolve(table, metric, ["median"], keys, chain, None, requested=geo)
    if median is None or median.value <= 0:
        raise ReferenceMissing(f"no positive median for {table}.{metric} keys={keys} geo={geo}")
    level = median.resolved_keys.get("geo_level")

    def at_level(stat: str) -> RefValue | None:
        return _resolve(table, metric, [stat], keys, chain, None, only_level=level, requested=geo)

    refs = [median]
    sigma: float | None = None
    note = ""
    p25, p75 = at_level("p25"), at_level("p75")
    if p25 and p75 and 0 < p25.value < p75.value:
        sigma = (math.log(p75.value) - math.log(p25.value)) / IQR_TO_SIGMA
        refs += [p25, p75]
        note = "sigma from p25/p75"
    else:
        p10, p90 = at_level("p10"), at_level("p90")
        if p10 and p90 and 0 < p10.value < p90.value:
            sigma = (math.log(p90.value) - math.log(p10.value)) / P10_P90_TO_SIGMA
            refs += [p10, p90]
            note = "sigma from p10/p90"
    sourced = sigma is not None
    if sigma is None:
        sigma = float(catalog.load_config()["default_log_sd"])
        note = "spread not sourced"
    return LogNormalRef(
        mu=math.log(median.value), sigma=sigma, refs=tuple(refs),
        quality=worst_quality([r.quality for r in refs]), spread_sourced=sourced, note=note,
    )


# --------------------------------------------------------------------------------------------
# interpolation (plan 02 §5.4)
# --------------------------------------------------------------------------------------------

def interpolate(
    table: str, metric: str, x_key: str, x: float, keys: dict[str, str], geo: GeoKey | None = None
) -> RefValue:
    """Linear interpolation of ``metric`` over the numeric key column ``x_key``.

    Below the first grid point the value is interpolated towards 0 at ``x = 0``; above the last
    point the last value is used; ``x <= 0`` gives 0. The first geography level with any grid
    point wins. Raises :class:`ReferenceMissing` if there is no grid.
    """
    df = load_table(table)
    if x_key not in df.columns:
        raise ValueError(f"table {table!r} has no key column {x_key!r}")
    key_cols = [c for c in _non_geo_keys(df) if c != x_key]
    unknown = set(keys) - set(key_cols) - {"geo_level", "geo_code"}
    if unknown:
        raise ValueError(f"table {table!r} has no key column(s) {sorted(unknown)}")
    df = df[df["metric"] == metric]
    chain = geo_chain(geo) if geo is not None else [GeoKey("country", catalog.DEFAULT_COUNTRY)]
    levels: list[GeoKey | None] = chain if _geo_columns(df) else [None]
    for place in levels:
        at = df if place is None else df[(df["geo_level"] == place.level) & (df["geo_code"] == place.code)]
        for stat in INTERPOLATE_STATS:
            rows = _pick_period(_match_keys(at[at["stat"] == stat], key_cols, keys), None)
            grid = _grid(rows, x_key)
            if grid is not None:
                return _interpolated(table, grid, x_key, x, key_cols, keys, place, geo)
    raise ReferenceMissing(f"no grid for {table}.{metric} keys={keys} geo={geo}")


def _grid(rows: pd.DataFrame, x_key: str) -> pd.DataFrame | None:
    if rows.empty:
        return None
    g = rows.assign(_x=pd.to_numeric(rows[x_key], errors="coerce")).dropna(subset=["_x"])
    if g.empty:
        return None
    # fewest wildcards among rows sharing an x; one row per x
    g = g.sort_values(["_x", "_wild"], kind="mergesort").drop_duplicates("_x")
    return g.reset_index(drop=True)


def _interpolated(table, grid, x_key, x, key_cols, keys, place, requested) -> RefValue:
    xs = [0.0, *grid["_x"].tolist()] if grid["_x"].iloc[0] > 0 else grid["_x"].tolist()
    ys = [0.0, *grid["value"].tolist()] if grid["_x"].iloc[0] > 0 else grid["value"].tolist()
    if x <= xs[0]:
        value, hi = ys[0], 0
    elif x >= xs[-1]:
        value, hi = ys[-1], len(xs) - 1
    else:
        hi = next(i for i, xv in enumerate(xs) if xv >= x)
        frac = (x - xs[hi - 1]) / (xs[hi] - xs[hi - 1])
        value = ys[hi - 1] + frac * (ys[hi] - ys[hi - 1])
    offset = len(xs) - len(grid)  # 1 if the synthetic (0, 0) point was added
    idx = max(hi - offset, 0)
    lo = max(idx - 1, 0)
    bracket = grid.iloc[[lo, idx]]
    row = grid.iloc[idx].copy()
    ref = _to_ref(table, row, key_cols, keys, place, requested)
    resolved = {**ref.resolved_keys, x_key: f"{x:g}"}
    return replace(
        ref, value=float(value), resolved_keys=resolved,
        quality=worst_quality(bracket["quality"].tolist()),
    )


# --------------------------------------------------------------------------------------------
# uprating (plan 02 §6.2)
# --------------------------------------------------------------------------------------------

def _month_index(period: str, annual_month: int) -> int | None:
    key = period_sort_key(period)
    if key is None:
        return None
    year, month = key
    return year * 12 + (month - 1 if month else annual_month - 1)


def _growth_series(series: str) -> tuple[dict[int, float], float | None]:
    """Yearly history ``{year: rate}`` and the long-run mean rate (or None) of a macro series."""
    df = load_table("macro")
    df = df[df["series"] == series]
    hist = df[(df["stat"] == "value") & df["period"].str.fullmatch(r"\d{4}")]
    long_run = df[(df["stat"] == "mean") & (df["period"] == LONG_RUN)]
    history = {int(p): float(v) for p, v in zip(hist["period"], hist["value"], strict=True)}
    return history, (float(long_run["value"].iloc[0]) if not long_run.empty else None)


def _factor(history: dict[int, float], long_run: float | None, m0: int, m1: int) -> float | None:
    """Price/wage index ratio between month indices (``year*12 + month - 1``), monthly compounding
    of the yearly rate of each calendar year; None if a needed year has no rate."""
    lo, hi = sorted((m0, m1))
    factor = 1.0
    for m in range(lo + 1, hi + 1):
        year = m // 12
        rate = history.get(year, long_run if year > max(history, default=-1) else None)
        if rate is None:
            return None
        factor *= (1.0 + rate) ** (1.0 / 12.0)
    return factor if m1 >= m0 else 1.0 / factor


def value_at(ref: RefValue, target_month: str, index: str | None) -> RefValue:
    """Scale ``ref`` to ``target_month`` (``YYYY-MM``) with the ``macro`` yearly history.

    ``index`` is ``'cpi'`` (prices, rents, premiums, tuition), ``'wage'`` (salaries) or ``None``
    (rates and rules: unchanged). A yearly value sits in month ``annual_period_month`` of its
    year. Beyond the last history year the long-run mean growth applies. Missing macro rows
    give the unscaled value and a ``REFERENCE_MISSING`` :class:`ReferenceWarning`.
    Idempotent: always rescales from the unscaled value.
    """
    if index is None:
        return ref
    if index not in UPRATING_SERIES:
        raise ValueError(f"unknown uprating index {index!r}; use 'cpi', 'wage' or None")
    base_value = ref.value / ref.uprating_factor
    annual_month = int(catalog.load_config()["annual_period_month"])
    target_key = period_sort_key(target_month)
    if target_key is None or target_key[1] == 0:
        raise ValueError(f"target_month must be YYYY-MM, got {target_month!r}")
    m0, m1 = _month_index(ref.period, annual_month), _month_index(target_month, annual_month)
    factor: float | None = None
    if m0 is not None:
        try:
            history, long_run = _growth_series(UPRATING_SERIES[index])
        except ReferenceMissing:
            history, long_run = {}, None
        factor = _factor(history, long_run, m0, m1) if (history or long_run is not None) else None
    if factor is None:
        warnings.warn(
            ReferenceWarning(
                "REFERENCE_MISSING",
                f"no macro series {UPRATING_SERIES[index]!r} to uprate {ref.table}.{ref.metric} "
                f"from {ref.period} to {target_month}; value left unscaled",
            ),
            stacklevel=2,
        )
        return replace(ref, value=base_value, uprating_factor=1.0)
    return replace(ref, value=base_value * factor, uprating_factor=factor)
