"""Reference lookups of one compile run: collect ``RefValue.warnings`` (plan 03 §7.10) and geography helpers.

Lookups happen per timeline segment, never per month or per path. Missing reference data never crashes: the
caller gets ``None`` and a ``REFERENCE_MISSING`` warning is recorded (plan 00 §4).
"""

from __future__ import annotations

import functools
from collections.abc import Sequence
from dataclasses import dataclass

from fintwin.reference import catalog
from fintwin.reference.catalog import GeoKey, ReferenceMissing
from fintwin.reference.lookup import RefValue, distribution, interpolate, lookup, value_at


@dataclass(frozen=True)
class CityInfo:
    city_id: str
    name: str
    canton: str
    great_region: str
    premium_region: str


@catalog.register_cache
@functools.lru_cache(maxsize=8)
def _cities(directory: str) -> dict[str, CityInfo]:
    df = catalog._catalogue_table(directory, "geo")
    return {r["city_id"]: CityInfo(r["city_id"], r["name"], r["canton"], r["great_region"], r["premium_region"])
            for r in df.to_dict("records")}


@catalog.register_cache
@functools.lru_cache(maxsize=8)
def _cantons(directory: str) -> dict[str, str]:
    df = catalog._catalogue_table(directory, "cantons")
    return {r["canton"]: r["great_region"] for r in df.to_dict("records")}


@catalog.register_cache
@functools.lru_cache(maxsize=8)
def _institutions(directory: str) -> dict[str, dict[str, str]]:
    df = catalog._catalogue_table(directory, "institutions")
    return {r["institution_id"]: dict(r) for r in df.to_dict("records")}


def city_info(city_id: str | None) -> CityInfo | None:
    """Canton, great region and premium region of a city id (None for unknown ids)."""
    if city_id is None:
        return None
    return _cities(str(catalog.reference_dir())).get(city_id)


def canton_region(canton: str) -> str | None:
    """FSO great region code of a canton (None if unknown)."""
    return _cantons(str(catalog.reference_dir())).get(canton)


def institution(institution_id: str) -> dict[str, str] | None:
    return _institutions(str(catalog.reference_dir())).get(institution_id)


def geo_for(city_id: str | None, canton: str) -> GeoKey:
    """City key if the city id is a known city, else the canton key."""
    if city_id is not None and city_info(city_id) is not None:
        return GeoKey("city", city_id)
    return GeoKey("canton", canton)


class Refs:
    """Wraps the reference API of one compile run and collects warnings (de-duplicated, sorted on read)."""

    def __init__(self) -> None:
        self._warnings: set[tuple[str, str]] = set()

    # -- warnings ---------------------------------------------------------------------------------
    def warn(self, code: str, message: str) -> None:
        self._warnings.add((code, message))

    def note(self, ref: RefValue) -> RefValue:
        self._warnings.update(ref.warnings)
        return ref

    @property
    def warnings(self) -> list[tuple[str, str]]:
        return sorted(self._warnings)

    # -- lookups ----------------------------------------------------------------------------------
    def lookup(self, table: str, metric: str, stat: str | Sequence[str], keys: dict[str, str],
               geo: GeoKey | None = None, period: str | None = None, *, drop: Sequence[str] = ()
               ) -> RefValue | None:
        """Like ``lookup`` but returns None (and warns ``REFERENCE_MISSING``) when nothing resolves.
        ``drop`` lists key names whose wildcard-fallback warning is expected and not reported."""
        try:
            ref = lookup(table, metric, stat, keys, geo=geo, period=period)
        except ReferenceMissing as exc:
            self.warn("REFERENCE_MISSING", str(exc))
            return None
        return self._note_filtered(ref, drop)

    def distribution(self, table: str, metric: str, keys: dict[str, str], geo: GeoKey | None = None,
                     period: str | None = None, *, drop: Sequence[str] = ()):
        try:
            dist = distribution(table, metric, keys, geo=geo, period=period)
        except ReferenceMissing as exc:
            self.warn("REFERENCE_MISSING", str(exc))
            return None
        for ref in dist.refs:
            self._note_filtered(ref, drop)
        if not dist.spread_sourced:
            self.warn("SPREAD_NOT_SOURCED", f"{table}.{metric}: spread not sourced; default log sd used")
        return dist

    def interpolate(self, table: str, metric: str, x_key: str, x: float, keys: dict[str, str],
                    geo: GeoKey | None = None, period: str | None = None) -> RefValue | None:
        try:
            ref = interpolate(table, metric, x_key, x, keys, geo=geo, period=period)
        except ReferenceMissing as exc:
            self.warn("REFERENCE_MISSING", str(exc))
            return None
        return self.note(ref)

    def uprate(self, ref: RefValue, month: str, index: str | None, *, drop: Sequence[str] = ()) -> RefValue:
        """``value_at`` with its warnings collected (``drop``: expected wildcard keys, as in ``lookup``)."""
        return self._note_filtered(value_at(ref, month, index), drop)

    def rule(self, rule_id: str, canton: str | None, period: str | None = None) -> RefValue | None:
        """A rule value: scope ``canton`` first, then ``CH`` (plan 02 §5.10, plan 03 §7.3). Missing -> None."""
        scopes = [canton, "CH"] if canton and canton != "CH" else ["CH"]
        for scope in scopes:
            try:
                ref = lookup("rules", "value", ("value", "rate"), {"rule_id": rule_id, "scope": scope},
                             period=period)
            except ReferenceMissing:
                continue
            return self.note(ref)
        self.warn("REFERENCE_MISSING", f"rules.{rule_id}: no value for scope {canton} or CH")
        return None

    def _note_filtered(self, ref: RefValue, drop: Sequence[str]) -> RefValue:
        for code, message in ref.warnings:
            if code == "REFERENCE_FALLBACK" and drop and _only_wildcards(message, drop):
                continue
            self._warnings.add((code, message))
        return ref


def _only_wildcards(message: str, expected: Sequence[str]) -> bool:
    """True if ``message`` is a wildcard-fallback warning that names only keys in ``expected``."""
    marker = "no value for the requested "
    if marker not in message:
        return False
    names = message.split(marker, 1)[1].split(";", 1)[0]
    return {n.strip() for n in names.split(",")} <= set(expected)
