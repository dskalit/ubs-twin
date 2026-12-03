"""Catalogue loading for reference data (plan 02 §3.1, §3.2, §4).

Loads ``catalog.csv``, ``sources.csv`` and the catalogue tables (cantons, cities, fields of
study, occupations, institutions, countries) from the reference-data folder.

The folder is ``$FINTWIN_REFERENCE_DIR`` if set, else ``<repo>/reference-data``. All loaders
cache per resolved folder; call :func:`clear_caches` after changing files or the variable.
"""

from __future__ import annotations

import contextlib
import functools
import json
import os
import re
import unicodedata
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeVar

import pandas as pd

_F = TypeVar("_F", bound=Callable[..., Any])
ENV_REFERENCE_DIR = "FINTWIN_REFERENCE_DIR"
PLACEHOLDER_SOURCE_ID = "placeholder"

ENV_REPO_ROOT = "FINTWIN_REPO_ROOT"
_REPO_ROOT = Path(__file__).resolve().parents[4]
_MODELLING_ROOT = Path(__file__).resolve().parents[3]

SOURCE_COLUMNS = [
    "source_id", "provider", "dataset_title", "dataset_code", "url", "geography",
    "reference_period", "retrieved", "license", "attribution", "notes",
]
CATALOG_COLUMNS = ["table_id", "file", "priority", "key_columns", "metrics", "status", "notes"]
CATALOG_STATUS = ("planned", "in_progress", "done")

#: Columns of each catalogue table (plan 02 §4), in file order.
CATALOGUE_TABLES: dict[str, list[str]] = {
    "cantons": ["canton", "name_en", "great_region", "language", "source_id", "notes"],
    "geo": ["city_id", "name", "aliases", "canton", "great_region", "premium_region", "country",
            "source_id", "notes"],
    "fields_of_study": ["field_id", "label_en", "fso_field_code", "fso_field_label", "source_id", "notes"],
    "occupations": ["occupation_id", "label_en", "isco08_code", "typical_education", "source_id", "notes"],
    "institutions": ["institution_id", "name", "type", "city_id", "url", "source_id", "notes"],
    "countries": ["country", "name_en", "currency", "source_id", "notes"],
}
#: The id column of each catalogue table.
CATALOGUE_ID_COLUMN: dict[str, str] = {
    "cantons": "canton", "geo": "city_id", "fields_of_study": "field_id",
    "occupations": "occupation_id", "institutions": "institution_id", "countries": "country",
}
INSTITUTION_TYPES = ("university", "federal_institute", "uas", "teacher_education")
GEO_LEVELS = ("city", "canton", "region", "country")
DEFAULT_COUNTRY = "CH"


class ReferenceMissing(LookupError):
    """No reference value (or table, or source) could be resolved; the caller decides what to do."""


@dataclass(frozen=True)
class GeoKey:
    """A place at one geography level: ``city`` (id from geo.csv), ``canton`` (``VD``),
    ``region`` (FSO great-region code ``CH01``) or ``country`` (ISO code ``CH``)."""

    level: str
    code: str

    def __post_init__(self) -> None:
        if self.level not in GEO_LEVELS:
            raise ValueError(f"unknown geo level {self.level!r}; expected one of {GEO_LEVELS}")


@dataclass(frozen=True)
class Source:
    """One row of ``sources.csv`` (plan 02 §3.1)."""

    source_id: str
    provider: str
    dataset_title: str
    dataset_code: str
    url: str
    geography: str
    reference_period: str
    retrieved: str
    license: str
    attribution: str
    notes: str


def repo_root() -> Path:
    """Repository root: ``$FINTWIN_REPO_ROOT`` if set, else derived from this file's location."""
    env = os.environ.get(ENV_REPO_ROOT)
    return Path(env).resolve() if env else _REPO_ROOT


@functools.lru_cache(maxsize=32)
def _resolved(path: str) -> Path:
    return Path(path).resolve()


def reference_dir() -> Path:
    """Folder holding ``catalog.csv``, ``sources.csv`` and ``tables/``."""
    env = os.environ.get(ENV_REFERENCE_DIR)
    return _resolved(env) if env else repo_root() / "reference-data"


_CACHED: list[Any] = []


def register_cache(fn: _F) -> _F:
    """Register an ``lru_cache``-d loader so :func:`clear_caches` empties it too; returns ``fn``."""
    _CACHED.append(fn)
    return fn


def clear_caches() -> None:
    """Forget everything loaded so far (after editing files or changing the folder)."""
    for fn in _CACHED:
        fn.cache_clear()


@contextlib.contextmanager
def use_reference_dir(path: str | Path) -> Iterator[Path]:
    """Temporarily point the loaders at ``path`` (used by the validator and tests)."""
    previous = os.environ.get(ENV_REFERENCE_DIR)
    os.environ[ENV_REFERENCE_DIR] = str(Path(path).resolve())
    clear_caches()
    try:
        yield Path(path).resolve()
    finally:
        if previous is None:
            os.environ.pop(ENV_REFERENCE_DIR, None)
        else:
            os.environ[ENV_REFERENCE_DIR] = previous
        clear_caches()


def read_csv_strings(path: Path) -> pd.DataFrame:
    """Read a CSV with every cell as a string and no NaN conversion (empty cell = '')."""
    return pd.read_csv(path, dtype=str, keep_default_na=False, na_filter=False, encoding="utf-8")


def load_config_file(name: str) -> dict[str, Any]:
    """``modelling/config/<name>.json`` without the ``_*`` documentation keys (cached; do not mutate)."""
    return _config(name)


@functools.lru_cache(maxsize=8)
def _config(name: str) -> dict[str, Any]:
    with (_MODELLING_ROOT / "config" / f"{name}.json").open(encoding="utf-8") as fh:
        raw = json.load(fh)
    return {k: v for k, v in raw.items() if not k.startswith("_")}


def load_config() -> dict[str, Any]:
    """``modelling/config/reference_defaults.json`` without the ``_comment`` keys (cached)."""
    return _config("reference_defaults")


def normalise_name(text: str) -> str:
    """Lower-case, strip diacritics and punctuation: ``'St. Gallen'`` -> ``'st gallen'``."""
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", stripped.lower()).strip()


@register_cache
@functools.lru_cache(maxsize=8)
def _sources(directory: str) -> dict[str, Source]:
    path = Path(directory) / "sources.csv"
    if not path.exists():
        return {}
    df = read_csv_strings(path)
    out: dict[str, Source] = {}
    for rec in df.to_dict("records"):
        row = {c: rec.get(c, "") for c in SOURCE_COLUMNS}
        out[row["source_id"]] = Source(**row)
    return out


@register_cache
@functools.lru_cache(maxsize=8)
def _catalog(directory: str) -> pd.DataFrame:
    path = Path(directory) / "catalog.csv"
    if not path.exists():
        return pd.DataFrame(columns=CATALOG_COLUMNS)
    return read_csv_strings(path)


@register_cache
@functools.lru_cache(maxsize=64)
def _catalogue_table(directory: str, name: str) -> pd.DataFrame:
    path = Path(directory) / "tables" / f"{name}.csv"
    if not path.exists():
        return pd.DataFrame(columns=CATALOGUE_TABLES[name])
    return read_csv_strings(path)


@register_cache
@functools.lru_cache(maxsize=8)
def _geo_index(directory: str) -> dict[str, str]:
    """Normalised name/alias/id -> city_id."""
    index: dict[str, str] = {}
    for rec in _catalogue_table(directory, "geo").to_dict("records"):
        cid = rec["city_id"]
        names = [cid, rec["name"], *[a for a in rec["aliases"].split(";") if a.strip()]]
        for name in names:
            index.setdefault(normalise_name(name), cid)
    return index



def load_sources() -> dict[str, Source]:
    """All sources by ``source_id``."""
    return _sources(str(reference_dir()))


def load_catalog() -> pd.DataFrame:
    """``catalog.csv`` as strings."""
    return _catalog(str(reference_dir())).copy()


def load_catalogue_table(name: str) -> pd.DataFrame:
    """A catalogue table (``cantons``, ``geo``, ``fields_of_study``, ``occupations``,
    ``institutions``, ``countries``) as strings; empty frame with the right columns if missing."""
    if name not in CATALOGUE_TABLES:
        raise KeyError(f"unknown catalogue table {name!r}")
    return _catalogue_table(str(reference_dir()), name).copy()


def catalogue_ids(name: str) -> list[str]:
    """Ids of a catalogue table in file order."""
    return _catalogue_table(str(reference_dir()), name)[CATALOGUE_ID_COLUMN[name]].tolist()


def table_keys(table_id: str) -> list[str]:
    """Key columns of a value table, from ``catalog.csv`` (``key_columns`` split on ';')."""
    return table_keys_in(str(reference_dir()), table_id)


def table_keys_in(directory: str, table_id: str) -> list[str]:
    """Like :func:`table_keys` for an explicit folder."""
    cat = _catalog(directory)
    rows = cat[cat["table_id"] == table_id]
    if rows.empty:
        raise ReferenceMissing(f"table {table_id!r} is not in catalog.csv")
    return [k for k in rows.iloc[0]["key_columns"].split(";") if k]


def resolve_city(name: str, canton: str | None = None) -> GeoKey:
    """Match a spelling against ``geo.csv`` names and aliases (case and diacritics insensitive).

    Unknown municipality: with ``canton`` the canton key is returned (plan 02 §4.1 fallback),
    otherwise :class:`ReferenceMissing` is raised.
    """
    cid = _geo_index(str(reference_dir())).get(normalise_name(name))
    if cid is not None:
        return GeoKey("city", cid)
    if canton:
        return GeoKey("canton", canton.upper())
    raise ReferenceMissing(f"city {name!r} is not in geo.csv and no canton was given")


@register_cache
@functools.lru_cache(maxsize=8)
def _geo_maps(directory: str) -> tuple[dict[str, tuple[str, str]], dict[str, str]]:
    """``city_id -> (canton, great_region)`` and ``canton -> great_region``."""
    cities = {r["city_id"]: (r["canton"], r["great_region"])
              for r in _catalogue_table(directory, "geo").to_dict("records")}
    cantons = {r["canton"]: r["great_region"] for r in _catalogue_table(directory, "cantons").to_dict("records")}
    return cities, cantons


@register_cache
@functools.lru_cache(maxsize=4096)
def _geo_chain(directory: str, geo: GeoKey) -> tuple[GeoKey, ...]:
    cities, cantons = _geo_maps(directory)
    chain = [geo]
    canton: str | None = None
    region: str | None = None
    if geo.level == "city" and geo.code in cities:
        canton, region = cities[geo.code]
        chain.append(GeoKey("canton", canton))
    elif geo.level == "canton":
        canton = geo.code
        region = cantons.get(canton)
    if geo.level in ("city", "canton") and region:
        chain.append(GeoKey("region", region))
    if geo.level != "country":
        chain.append(GeoKey("country", DEFAULT_COUNTRY))
    return tuple(chain)


def geo_chain(geo: GeoKey) -> list[GeoKey]:
    """Fallback chain ``city -> canton -> region -> country`` (plan 02 §6), starting at ``geo``.

    Levels that cannot be derived (unknown city or canton) are skipped; the country ``CH`` is
    appended for Swiss places. A foreign country key stays alone.
    """
    return list(_geo_chain(str(reference_dir()), geo))
