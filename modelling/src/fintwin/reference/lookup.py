"""Lookups with fallbacks, distributions from quantiles, interpolation, uprating (plan 02 §6, §7).

Preference order: geography first (``city -> canton -> region -> country``); at each level an exact
key value beats ``all``, then the ``stat`` preference order, then the latest period <= the requested
one (else the earliest later period, flagged). Warnings (``REFERENCE_FALLBACK``,
``REFERENCE_MISSING``) travel with the values in :attr:`RefValue.warnings`; callers collect them.

Tables are indexed once per reference folder (read-only) and resolutions are memoised, so repeated
lookups cost microseconds.
"""

from __future__ import annotations

import functools
import math
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import NamedTuple

from fintwin.reference import catalog, tables
from fintwin.reference.catalog import GeoKey, ReferenceMissing, geo_chain, resolve_city
from fintwin.reference.tables import LONG_RUN, WILDCARD, load_table, period_sort_key, worst_quality

__all__ = [
    "GeoKey", "LogNormalRef", "RefValue", "ReferenceMissing", "distribution", "interpolate", "lookup",
    "resolve_city", "value_at",
]

#: log-normal sigma from the interquartile range: (ln p75 - ln p25) / (2 * z_0.75)
IQR_TO_SIGMA = 1.349
#: log-normal sigma from p10/p90: (ln p90 - ln p10) / (2 * z_0.90)
P10_P90_TO_SIGMA = 2.563
INTERPOLATE_STATS = ("value", "rate", "mean", "median")
UPRATING_SERIES = {"cpi": "cpi_inflation", "wage": "nominal_wage_growth"}
FALLBACK = "REFERENCE_FALLBACK"
MISSING = "REFERENCE_MISSING"

Pairs = tuple[tuple[str, str], ...]
Period = tuple[int, int]


@dataclass(frozen=True)
class RefValue:
    """A resolved reference value with everything needed for a trace or citation (immutable)."""

    value: float
    unit: str
    table: str
    metric: str
    stat: str
    period: str
    source_id: str
    quality: str
    fallback_level: str  # exact | city | canton | region | country | wildcard
    resolved_keys: Pairs  # sorted (key, value) pairs; ``keys_dict()`` gives a dict copy
    uprating_factor: float = 1.0
    warnings: Pairs = ()  # (code, message), e.g. ("REFERENCE_FALLBACK", "...")
    note: str = ""  # ``notes`` of the table row used (where to find the number in the publication);
    # interpolated values join the notes of the base rows with " | "

    def keys_dict(self) -> dict[str, str]:
        """``resolved_keys`` as a fresh dict (includes ``geo_level``/``geo_code`` and, if the period
        fell back to a later one, ``period``)."""
        return dict(self.resolved_keys)


@dataclass(frozen=True)
class LogNormalRef:
    """Log-normal ``ln X ~ N(mu, sigma)`` built from quantiles (plan 02 §6.1)."""

    mu: float
    sigma: float
    refs: tuple[RefValue, ...]
    quality: str
    spread_sourced: bool  # False: sigma is ``default_log_sd`` ("spread not sourced")

    @property
    def median(self) -> float:
        return math.exp(self.mu)


# --------------------------------------------------------------------------------------------
# table index
# --------------------------------------------------------------------------------------------

class _Row(NamedTuple):
    keys: tuple[str, ...]  # values of the non-geographic key columns, in ``key_cols`` order
    metric: str
    stat: str
    value: float
    unit: str
    period: str
    source_id: str
    quality: str
    pk: Period | None  # sortable period, None for long_run
    note: str = ""


@dataclass(frozen=True)
class _Index:
    key_cols: tuple[str, ...]
    has_geo: bool
    by_place: dict[tuple[str, str | None, str | None], tuple[_Row, ...]]
    flat: tuple[_Row, ...]


@catalog.register_cache
@functools.lru_cache(maxsize=64)
def _index_in(directory: str, table: str) -> _Index:
    df = tables._load(directory, table)
    all_keys = list(df.columns[: -len(tables.STANDARD_COLUMNS)])
    has_geo = "geo_level" in all_keys and "geo_code" in all_keys
    key_cols = tuple(c for c in all_keys if c not in ("geo_level", "geo_code"))
    groups: dict[tuple[str, str | None, str | None], list[_Row]] = defaultdict(list)
    flat: list[_Row] = []
    for rec in df.to_dict("records"):
        row = _Row(
            tuple(rec[c] for c in key_cols), rec["metric"], rec["stat"], float(rec["value"]), rec["unit"],
            rec["period"], rec["source_id"], rec["quality"], period_sort_key(rec["period"]),
            str(rec["notes"]).strip(),
        )
        place = (rec["geo_level"], rec["geo_code"]) if has_geo else (None, None)
        groups[(row.metric, *place)].append(row)
        flat.append(row)
    return _Index(key_cols, has_geo, {k: tuple(v) for k, v in groups.items()}, tuple(flat))


def _index(table: str) -> _Index:
    return _index_in(str(catalog.reference_dir()), table)


def _levels(idx: _Index, chain: tuple[GeoKey, ...] | None, only_level: str | None = None
            ) -> list[GeoKey | None]:
    if not idx.has_geo:
        return [None]
    places: list[GeoKey | None] = list(chain or (GeoKey("country", catalog.DEFAULT_COUNTRY),))
    return [p for p in places if only_level is None or (p is not None and p.level == only_level)]


def _rows_at(idx: _Index, metric: str, place: GeoKey | None) -> tuple[_Row, ...]:
    if place is None:
        return idx.by_place.get((metric, None, None), ())
    return idx.by_place.get((metric, place.level, place.code), ())


def _check_keys(idx: _Index, table: str, keys: dict[str, str]) -> None:
    unknown = set(keys) - set(idx.key_cols) - {"geo_level", "geo_code"}
    if unknown:
        raise ValueError(f"table {table!r} has no key column(s) {sorted(unknown)}; keys are {list(idx.key_cols)}")


def _wants(idx: _Index, keys: dict[str, str]) -> tuple[str, ...]:
    return tuple(str(keys.get(c, WILDCARD)) for c in idx.key_cols)


def _wild(row: _Row, wants: tuple[str, ...], skip: int | None = None) -> int | None:
    """Number of ``all`` wildcards needed to match ``row`` to ``wants``; None if it does not match."""
    wild = 0
    for i, (have, want) in enumerate(zip(row.keys, wants, strict=True)):
        if have == want or i == skip:
            continue
        if have != WILDCARD:
            return None
        wild += 1
    return wild


def _check_period(period: str | None) -> None:
    if period is not None and period != LONG_RUN and period_sort_key(period) is None:
        raise ValueError(f"invalid period {period!r}; use YYYY, YYYY-MM or 'long_run'")


def _pick_period(rows: Sequence[_Row], period: str | None) -> list[_Row]:
    """Rows of the period resolved from the request: latest <= request (default: latest overall);
    if none is that early, the earliest later one; ``long_run`` rows only if no dated row exists."""
    if not rows:
        return []
    if period == LONG_RUN:
        return [r for r in rows if r.pk is None]
    dated = [r for r in rows if r.pk is not None]
    if not dated:
        return list(rows)
    if period is None:
        best = max(r.pk for r in dated)
    else:
        limit = period_sort_key(period)
        earlier = [r.pk for r in dated if r.pk <= limit]
        best = max(earlier) if earlier else min(r.pk for r in dated)
    return [r for r in dated if r.pk == best]


def _best_at_level(idx: _Index, rows: Sequence[_Row], stats: Sequence[str], wants: tuple[str, ...],
                   period: str | None) -> _Row | None:
    """Fewest ``all`` wildcards, then stat order, then period; ties broken by key values."""
    rank = {s: i for i, s in enumerate(stats)}
    groups: dict[tuple[int, int], list[_Row]] = defaultdict(list)
    for row in rows:
        if row.stat in rank:
            wild = _wild(row, wants)
            if wild is not None:
                groups[(wild, rank[row.stat])].append(row)
    for group_key in sorted(groups):
        chosen = _pick_period(groups[group_key], period)
        if chosen:
            return min(chosen, key=lambda r: r.keys)
    return None


# --------------------------------------------------------------------------------------------
# building RefValues
# --------------------------------------------------------------------------------------------

def _make_ref(table: str, idx: _Index, row: _Row, place: GeoKey | None, requested: GeoKey | None,
              wants: tuple[str, ...], period: str | None, skip: int | None = None) -> RefValue:
    resolved = dict(zip(idx.key_cols, row.keys, strict=True))
    wildcards = [c for i, (c, want) in enumerate(zip(idx.key_cols, wants, strict=True))
                 if row.keys[i] == WILDCARD and want != WILDCARD and i != skip]
    notes: list[tuple[str, str]] = []
    coarser = place is not None and requested is not None and place.level != requested.level
    if place is None:
        level = "wildcard" if wildcards else "exact"
    else:
        resolved["geo_level"], resolved["geo_code"] = place.level, place.code
        level = place.level if coarser else ("wildcard" if wildcards else place.level)
    where = f"{table}.{row.metric}"
    if coarser:
        notes.append((FALLBACK, f"{where}: no value for {requested.level} {requested.code}; "
                                f"used {place.level} {place.code}"))
    if wildcards:
        notes.append((FALLBACK, f"{where}: no value for the requested {', '.join(wildcards)}; used 'all'"))
    limit = period_sort_key(period) if period and period != LONG_RUN else None
    if limit is not None and row.pk is not None and row.pk > limit:
        resolved["period"] = row.period
        notes.append((FALLBACK, f"{where}: no value for period <= {period}; used the earliest later period "
                                f"{row.period}"))
    return RefValue(
        value=row.value, unit=row.unit, table=table, metric=row.metric, stat=row.stat, period=row.period,
        source_id=row.source_id, quality=row.quality, fallback_level=level,
        resolved_keys=tuple(sorted(resolved.items())), warnings=tuple(notes), note=row.note,
    )


def _norm_stats(stat: str | Sequence[str]) -> tuple[str, ...]:
    return (stat,) if isinstance(stat, str) else tuple(stat)


@catalog.register_cache
@functools.lru_cache(maxsize=65536)
def _resolve(directory: str, table: str, metric: str, stats: tuple[str, ...], keys: Pairs,
             chain: tuple[GeoKey, ...] | None, period: str | None) -> RefValue | None:
    idx = _index_in(directory, table)
    key_dict = dict(keys)
    _check_keys(idx, table, key_dict)
    wants = _wants(idx, key_dict)
    for place in _levels(idx, chain):
        hit = _best_at_level(idx, _rows_at(idx, metric, place), stats, wants, period)
        if hit is not None:
            return _make_ref(table, idx, hit, place, chain[0] if chain else None, wants, period)
    return None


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
    ``YYYY-MM`` or ``long_run`` (default: latest available). Fallbacks are listed in
    ``RefValue.warnings``.
    """
    _check_period(period)
    chain = tuple(geo_chain(geo)) if geo is not None else None
    directory = str(catalog.reference_dir())
    key_pairs = tuple(sorted((str(k), str(v)) for k, v in keys.items()))
    ref = _resolve(directory, table, metric, _norm_stats(stat), key_pairs, chain, period)
    if ref is None:
        raise ReferenceMissing(
            f"no value for {table}.{metric} stat={stat} keys={keys} geo={geo} period={period}"
        )
    return ref


# --------------------------------------------------------------------------------------------
# distribution (plan 02 §6.1)
# --------------------------------------------------------------------------------------------

def distribution(
    table: str, metric: str, keys: dict[str, str], geo: GeoKey | None = None, period: str | None = None
) -> LogNormalRef:
    """Log-normal from quantiles: ``mu = ln(median)``, ``sigma = (ln p75 - ln p25)/1.349`` or
    ``(ln p90 - ln p10)/2.563``, else ``default_log_sd`` (``spread_sourced = False``).

    The quantiles come from the same resolved row set as the median: same key values (including
    ``all`` wildcards), same geography level, same period. Raises :class:`ReferenceMissing` if there
    is no positive median.
    """
    _check_period(period)
    idx = _index(table)
    key_dict = {str(k): str(v) for k, v in keys.items()}
    _check_keys(idx, table, key_dict)
    wants = _wants(idx, key_dict)
    chain = tuple(geo_chain(geo)) if geo is not None else None
    for place in _levels(idx, chain):
        rows = _rows_at(idx, metric, place)
        med = _best_at_level(idx, rows, ("median",), wants, period)
        if med is not None:
            break
    else:
        med, place, rows = None, None, ()
    if med is None or med.value <= 0:
        raise ReferenceMissing(f"no positive median for {table}.{metric} keys={keys} geo={geo}")
    requested = chain[0] if chain else None

    def same_set(stat: str) -> _Row | None:
        found = [r for r in rows if r.stat == stat and r.keys == med.keys and r.period == med.period]
        return found[0] if found else None

    def ref(row: _Row) -> RefValue:
        return _make_ref(table, idx, row, place, requested, wants, period)

    refs = [ref(med)]
    sigma: float | None = None
    for lo_stat, hi_stat, divisor in (("p25", "p75", IQR_TO_SIGMA), ("p10", "p90", P10_P90_TO_SIGMA)):
        lo, hi = same_set(lo_stat), same_set(hi_stat)
        if lo and hi and 0 < lo.value < hi.value:
            sigma = (math.log(hi.value) - math.log(lo.value)) / divisor
            refs += [ref(lo), ref(hi)]
            break
    sourced = sigma is not None
    if sigma is None:
        sigma = float(catalog.load_config()["default_log_sd"])
    return LogNormalRef(
        mu=math.log(med.value), sigma=sigma, refs=tuple(refs),
        quality=worst_quality([r.quality for r in refs]), spread_sourced=sourced,
    )


# --------------------------------------------------------------------------------------------
# interpolation (plan 02 §5.4)
# --------------------------------------------------------------------------------------------

def interpolate(
    table: str, metric: str, x_key: str, x: float, keys: dict[str, str], geo: GeoKey | None = None,
    period: str | None = None,
) -> RefValue:
    """Linear interpolation of ``metric`` over the numeric key column ``x_key``.

    Below the first grid point the value is interpolated towards 0 at ``x = 0``; above the last
    point the last value is used; ``x <= 0`` gives 0. The first geography level with any grid
    wins; the whole grid uses one period (latest <= ``period``, default latest). Raises
    :class:`ReferenceMissing` if there is no grid.
    """
    _check_period(period)
    idx = _index(table)
    if x_key not in idx.key_cols:
        raise ValueError(f"table {table!r} has no key column {x_key!r}")
    key_dict = {str(k): str(v) for k, v in keys.items()}
    _check_keys(idx, table, key_dict)
    xi = idx.key_cols.index(x_key)
    wants = _wants(idx, key_dict)
    chain = tuple(geo_chain(geo)) if geo is not None else None
    for place in _levels(idx, chain):
        rows = _rows_at(idx, metric, place)
        for stat in INTERPOLATE_STATS:
            grid = _grid([r for r in rows if r.stat == stat], wants, xi, period)
            if grid:
                return _interpolated(table, idx, grid, x_key, x, place, chain[0] if chain else None,
                                     wants, xi, period)
    raise ReferenceMissing(f"no grid for {table}.{metric} keys={keys} geo={geo}")


def _grid(rows: list[_Row], wants: tuple[str, ...], xi: int, period: str | None) -> list[tuple[float, _Row]]:
    """(x, row) sorted by x; one period for all points, one row per x (fewest wildcards)."""
    matched = [r for r in rows if _wild(r, wants, skip=xi) is not None and _is_number(r.keys[xi])]
    best: dict[float, tuple[int, _Row]] = {}
    for row in _pick_period(matched, period):
        x = float(row.keys[xi])
        wild = _wild(row, wants, skip=xi) or 0
        if x not in best or wild < best[x][0]:
            best[x] = (wild, row)
    return sorted(((x, r) for x, (_, r) in best.items()), key=lambda t: t[0])


def _is_number(text: str) -> bool:
    try:
        float(text)
    except ValueError:
        return False
    return True


def _interpolated(table: str, idx: _Index, grid: list[tuple[float, _Row]], x_key: str, x: float,
                  place: GeoKey | None, requested: GeoKey | None, wants: tuple[str, ...], xi: int,
                  period: str | None) -> RefValue:
    points = [(0.0, 0.0, None)] if grid[0][0] > 0 else []  # towards 0 at 0 below the first point
    points += [(gx, row.value, row) for gx, row in grid]
    if x <= points[0][0]:
        hi, value = 0, points[0][1]
    elif x >= points[-1][0]:
        hi, value = len(points) - 1, points[-1][1]
    else:
        hi = next(i for i, p in enumerate(points) if p[0] >= x)
        (x0, y0, _), (x1, y1, _) = points[hi - 1], points[hi]
        value = y0 + (x - x0) / (x1 - x0) * (y1 - y0)
    bracket = [p[2] for p in (points[max(hi - 1, 0)], points[hi]) if p[2] is not None]
    upper = points[hi][2] or grid[0][1]
    ref = _make_ref(table, idx, upper, place, requested, wants, period, skip=xi)
    resolved = {**ref.keys_dict(), x_key: f"{x:g}"}
    note = " | ".join(dict.fromkeys(r.note for r in (bracket or [upper]) if r.note))
    return replace(
        ref, value=float(value), resolved_keys=tuple(sorted(resolved.items())),
        quality=worst_quality([r.quality for r in bracket] or [upper.quality]), note=note,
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


@catalog.register_cache
@functools.lru_cache(maxsize=16)
def _growth_in(directory: str, series: str) -> tuple[dict[int, float], float | None]:
    """Yearly history ``{year: rate}`` and the long-run mean rate (or None) of a macro series."""
    try:
        flat = _index_in(directory, "macro").flat
    except ReferenceMissing:
        return {}, None
    rows = [r for r in flat if r.keys == (series,)]
    history = {r.pk[0]: r.value for r in rows if r.stat == "value" and r.pk is not None and r.pk[1] == 0}
    long_run = [r.value for r in rows if r.stat == "mean" and r.period == LONG_RUN]
    return history, (long_run[0] if long_run else None)


def _factor(history: dict[int, float], long_run: float | None, m0: int, m1: int) -> float | None:
    """Price/wage index ratio between month indices (``year*12 + month - 1``), monthly compounding
    of the yearly rate of each calendar year; None if a needed year has no rate."""
    lo, hi = sorted((m0, m1))
    last_year = max(history, default=-1)
    factor = 1.0
    for m in range(lo + 1, hi + 1):
        year = m // 12
        rate = history.get(year, long_run if year > last_year else None)
        if rate is None:
            return None
        factor *= (1.0 + rate) ** (1.0 / 12.0)
    return factor if m1 >= m0 else 1.0 / factor


def value_at(ref: RefValue, target_month: str, index: str | None) -> RefValue:
    """Scale ``ref`` to ``target_month`` (``YYYY-MM``) with the ``macro`` yearly history.

    ``index`` is ``'cpi'`` (prices, rents, premiums, tuition), ``'wage'`` (salaries) or ``None``
    (rates and rules: unchanged). A yearly value sits in month ``annual_period_month`` of its
    year. Beyond the last history year the long-run mean growth applies. Missing macro rows give
    the unscaled value and a ``REFERENCE_MISSING`` entry in ``warnings``. Idempotent: always
    rescales from the unscaled value.
    """
    if index is None:
        return ref
    if index not in UPRATING_SERIES:
        raise ValueError(f"unknown uprating index {index!r}; use 'cpi', 'wage' or None")
    target_key = period_sort_key(target_month)
    if target_key is None or target_key[1] == 0:
        raise ValueError(f"target_month must be YYYY-MM, got {target_month!r}")
    base_value = ref.value / ref.uprating_factor
    annual_month = int(catalog.load_config()["annual_period_month"])
    m0, m1 = _month_index(ref.period, annual_month), _month_index(target_month, annual_month)
    series = UPRATING_SERIES[index]
    history, long_run = _growth_in(str(catalog.reference_dir()), series)
    factor = None
    if m0 is not None and m1 is not None and (history or long_run is not None):
        factor = _factor(history, long_run, m0, m1)
    if factor is None:
        note = (MISSING, f"no macro series {series!r} to uprate {ref.table}.{ref.metric} from {ref.period} "
                         f"to {target_month}; value left unscaled")
        return replace(ref, value=base_value, uprating_factor=1.0, warnings=(*ref.warnings, note))
    return replace(ref, value=base_value * factor, uprating_factor=factor)
