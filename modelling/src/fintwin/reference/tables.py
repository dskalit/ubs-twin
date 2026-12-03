"""Value tables: loading, typing and structural checks (plan 02 §3, §9).

Every value table ``reference-data/tables/<table_id>.csv`` has table-specific key columns
(listed in ``catalog.csv``) followed by :data:`STANDARD_COLUMNS`.
"""

from __future__ import annotations

import functools
import re
from pathlib import Path

import numpy as np
import pandas as pd

from fintwin.reference import catalog
from fintwin.reference.catalog import ReferenceMissing

STANDARD_COLUMNS = ["metric", "stat", "value", "unit", "period", "source_id", "quality", "notes"]
STATS = ("value", "mean", "median", "p10", "p25", "p75", "p90", "sd", "rate")
UNITS = (
    "CHF/month", "CHF/year", "CHF/semester", "CHF/hour", "CHF", "years", "fraction", "fraction/year",
    "fraction/month", "months", "semesters", "index", "count",
)
QUALITIES = ("official", "official_derived", "estimate", "placeholder")
#: Order used to report the weakest quality among several values.
QUALITY_RANK = {q: i for i, q in enumerate(QUALITIES)}
PERIOD_RE = re.compile(r"^(\d{4})(?:-(0[1-9]|1[0-2]))?$")
LONG_RUN = "long_run"
WILDCARD = "all"


def period_sort_key(period: str) -> tuple[int, int] | None:
    """``'2023'`` -> (2023, 0); ``'2023-05'`` -> (2023, 5); ``'long_run'`` or invalid -> None."""
    m = PERIOD_RE.match(period)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2) or 0)


def worst_quality(qualities: list[str]) -> str:
    """The weakest of several quality labels (placeholder is the weakest)."""
    return max(qualities, key=lambda q: QUALITY_RANK.get(q, len(QUALITIES)))


def table_path(table_id: str) -> Path:
    return catalog.reference_dir() / "tables" / f"{table_id}.csv"


@catalog.register_cache
@functools.lru_cache(maxsize=64)
def _load(directory: str, table_id: str) -> pd.DataFrame:
    keys = catalog.table_keys_in(directory, table_id)
    path = Path(directory) / "tables" / f"{table_id}.csv"
    if not path.exists():
        raise ReferenceMissing(f"table file {path.name} does not exist")
    df = catalog.read_csv_strings(path)
    expected = [*keys, *STANDARD_COLUMNS]
    if list(df.columns) != expected:
        raise ReferenceMissing(
            f"table {table_id!r} has columns {list(df.columns)}, expected {expected}"
        )
    values = pd.to_numeric(df["value"], errors="coerce").astype(float)
    ok = np.isfinite(values.to_numpy())
    df = df[ok].copy()  # rows with empty / non-finite values are ignored (validator reports them)
    df["value"] = values[ok]
    return df.reset_index(drop=True)


def load_table(table_id: str) -> pd.DataFrame:
    """A value table: key columns and text columns as strings, ``value`` as float.

    The returned frame is the shared cached one: treat it as read-only (no per-call copy).
    Raises :class:`ReferenceMissing` when the table or its catalog row is missing or malformed.
    Rows whose ``value`` is empty or not finite are dropped here; the validator reports them.
    """
    return _load(str(catalog.reference_dir()), table_id)


def has_table(table_id: str) -> bool:
    try:
        load_table(table_id)
    except ReferenceMissing:
        return False
    return True
