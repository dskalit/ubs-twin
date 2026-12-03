"""Reference-data validator and coverage report (plan 02 §9).

``python -m fintwin.reference.validate [--dir DIR] [--coverage-out FILE | --no-coverage]``

Errors give a non-zero exit code. The coverage report is informational and never an error.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import math
import re
import sys
from collections import Counter
from collections.abc import Callable
from pathlib import Path

import pandas as pd

from fintwin.reference import catalog, tables
from fintwin.reference.catalog import (
    CATALOG_COLUMNS,
    CATALOG_STATUS,
    CATALOGUE_ID_COLUMN,
    CATALOGUE_TABLES,
    GEO_LEVELS,
    INSTITUTION_TYPES,
    PLACEHOLDER_SOURCE_ID,
    SOURCE_COLUMNS,
    GeoKey,
    ReferenceMissing,
    read_csv_strings,
    use_reference_dir,
)
from fintwin.reference.lookup import RefValue, interpolate, lookup
from fintwin.reference.tables import PERIOD_RE, QUALITIES, STANDARD_COLUMNS, STATS, UNITS

CHECKS_COLUMNS = ["table", "metric", "unit", "min", "max"]
SLUG_RE = re.compile(r"^[a-z0-9]+(_[a-z0-9]+)*$")
ID_RE = re.compile(r"^[a-z0-9]+(_[a-z0-9]+)*$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
GREAT_REGION_RE = re.compile(r"^CH0[1-7]$")
PRIORITIES = ("P1", "P2", "P3")
#: key column (value tables) -> catalogue table holding its ids
KEY_CATALOGUE = {
    "canton": "cantons", "occupation_id": "occupations", "field_id": "fields_of_study",
    "institution_id": "institutions", "country": "countries",
}
COVERAGE_ROOMS = ("room_in_shared_flat", "1", "2", "3")
COVERAGE_DEGREES = ("bachelor_uas", "bachelor_uni", "master_uni")
COVERAGE_HOUSEHOLDS = ("single", "married_no_children", "married_2_children")
COVERAGE_AGE_GROUPS = ("child_0_18", "young_adult_19_25", "adult_26_plus")


class _Errors:
    def __init__(self) -> None:
        self.items: list[str] = []

    def add(self, where: str, message: str) -> None:
        self.items.append(f"{where}: {message}")


def _read(path: Path, errors: _Errors, expected: list[str], name: str) -> pd.DataFrame | None:
    if not path.exists():
        errors.add(name, "file is missing")
        return None
    ragged = _ragged_lines(path)
    if ragged:
        errors.add(name, f"line(s) {ragged[:5]} do not have exactly as many fields as the header")
        return None
    try:
        df = read_csv_strings(path)
    except Exception as exc:  # malformed CSV
        errors.add(name, f"cannot be read as CSV ({exc})")
        return None
    if list(df.columns) != expected:
        errors.add(name, f"columns are {list(df.columns)}, expected {expected} (names and order)")
        return None
    return df


def _ragged_lines(path: Path) -> list[int]:
    """Line numbers (1-based, header = 1) whose field count differs from the header's."""
    with path.open(newline="", encoding="utf-8") as fh:
        reader = csv.reader(fh)
        width = len(next(reader, []))
        return [reader.line_num for row in reader if len(row) != width and row]


def _line(index: int) -> int:
    """CSV line number of a data row (header is line 1)."""
    return index + 2


# --------------------------------------------------------------------------------------------
# sources, catalog, catalogue tables
# --------------------------------------------------------------------------------------------

def _check_sources(root: Path, errors: _Errors) -> set[str]:
    df = _read(root / "sources.csv", errors, SOURCE_COLUMNS, "sources.csv")
    if df is None:
        return set()
    seen: set[str] = set()
    for i, row in df.iterrows():
        where = f"sources.csv:{_line(i)}"
        sid = row["source_id"]
        if not SLUG_RE.match(sid):
            errors.add(where, f"source_id {sid!r} is not a lowercase slug")
        if sid in seen:
            errors.add(where, f"duplicate source_id {sid!r}")
        seen.add(sid)
        for col in ("provider", "dataset_title"):
            if not row[col].strip():
                errors.add(where, f"{sid}: {col} is empty")
        if sid == PLACEHOLDER_SOURCE_ID:
            continue  # exempt from url/retrieved/license (plan 02 §3.1)
        for col in ("url", "retrieved", "license"):
            if not row[col].strip():
                errors.add(where, f"{sid}: {col} is empty")
        if row["retrieved"].strip():
            if not DATE_RE.match(row["retrieved"]) or not _valid_date(row["retrieved"]):
                errors.add(where, f"{sid}: retrieved {row['retrieved']!r} is not a YYYY-MM-DD date")
    if PLACEHOLDER_SOURCE_ID not in seen:
        errors.add("sources.csv", f"row {PLACEHOLDER_SOURCE_ID!r} is missing")
    return seen


def _valid_date(text: str) -> bool:
    try:
        dt.date.fromisoformat(text)
    except ValueError:
        return False
    return True


def _check_catalog(root: Path, errors: _Errors) -> pd.DataFrame | None:
    df = _read(root / "catalog.csv", errors, CATALOG_COLUMNS, "catalog.csv")
    if df is None:
        return None
    seen: set[str] = set()
    for i, row in df.iterrows():
        where = f"catalog.csv:{_line(i)}"
        tid = row["table_id"]
        if tid in seen:
            errors.add(where, f"duplicate table_id {tid!r}")
        seen.add(tid)
        if row["file"] != f"tables/{tid}.csv":
            errors.add(where, f"file is {row['file']!r}, expected 'tables/{tid}.csv'")
        if row["priority"] not in PRIORITIES:
            errors.add(where, f"{tid}: priority {row['priority']!r} not in {PRIORITIES}")
        if row["status"] not in CATALOG_STATUS:
            errors.add(where, f"{tid}: status {row['status']!r} not in {CATALOG_STATUS}")
        if not row["key_columns"].strip():
            errors.add(where, f"{tid}: key_columns is empty")
        exists = (root / row["file"]).exists()
        if row["status"] != "planned" and not exists:
            errors.add(where, f"{tid}: status is {row['status']!r} but {row['file']} is missing")
        if row["status"] == "planned" and exists:
            errors.add(where, f"{tid}: {row['file']} exists but status is still 'planned'")
    return df


def _check_catalogue_tables(root: Path, sources: set[str], errors: _Errors) -> dict[str, pd.DataFrame]:
    loaded: dict[str, pd.DataFrame] = {}
    for name, columns in CATALOGUE_TABLES.items():
        path = root / "tables" / f"{name}.csv"
        if not path.exists():
            continue
        df = _read(path, errors, columns, f"tables/{name}.csv")
        if df is None:
            continue
        loaded[name] = df
        idc = CATALOGUE_ID_COLUMN[name]
        seen: set[str] = set()
        for i, row in df.iterrows():
            where = f"tables/{name}.csv:{_line(i)}"
            ident = row[idc]
            upper = name in ("cantons", "countries")
            if not (re.fullmatch(r"[A-Z]{2}", ident) if upper else ID_RE.match(ident)):
                errors.add(where, f"{idc} {ident!r} has an invalid format")
            if ident in seen:
                errors.add(where, f"duplicate {idc} {ident!r}")
            seen.add(ident)
            if row["source_id"] not in sources:
                errors.add(where, f"source_id {row['source_id']!r} is not in sources.csv")
    _check_catalogue_links(loaded, errors)
    return loaded


def _check_catalogue_links(loaded: dict[str, pd.DataFrame], errors: _Errors) -> None:
    cantons = set(loaded["cantons"]["canton"]) if "cantons" in loaded else None
    regions = set(loaded["cantons"]["great_region"]) if "cantons" in loaded else None
    if "cantons" in loaded:
        for i, row in loaded["cantons"].iterrows():
            if not GREAT_REGION_RE.match(row["great_region"]):
                errors.add(f"tables/cantons.csv:{_line(i)}", f"great_region {row['great_region']!r} not CH01-CH07")
    if "geo" in loaded:
        names: dict[str, str] = {}
        for i, row in loaded["geo"].iterrows():
            where = f"tables/geo.csv:{_line(i)}"
            if cantons is not None and row["canton"] not in cantons:
                errors.add(where, f"canton {row['canton']!r} is not in cantons.csv")
            if regions is not None and row["great_region"] not in regions:
                errors.add(where, f"great_region {row['great_region']!r} is not in cantons.csv")
            if "cantons" in loaded and cantons is not None and row["canton"] in cantons:
                expected = loaded["cantons"].set_index("canton").loc[row["canton"], "great_region"]
                if row["great_region"] != expected:
                    errors.add(where, f"great_region {row['great_region']!r} differs from cantons.csv ({expected})")
            for alias in [row["city_id"], row["name"], *[a for a in row["aliases"].split(";") if a.strip()]]:
                key = catalog.normalise_name(alias)
                if names.setdefault(key, row["city_id"]) != row["city_id"]:
                    errors.add(where, f"alias {alias!r} also matches city {names[key]!r}")
    if "occupations" in loaded:
        for i, row in loaded["occupations"].iterrows():
            if not re.fullmatch(r"\d{4}", row["isco08_code"]):
                errors.add(f"tables/occupations.csv:{_line(i)}", f"isco08_code {row['isco08_code']!r} is not 4 digits")
    if "institutions" in loaded:
        cities = set(loaded["geo"]["city_id"]) if "geo" in loaded else None
        for i, row in loaded["institutions"].iterrows():
            where = f"tables/institutions.csv:{_line(i)}"
            if row["type"] not in INSTITUTION_TYPES:
                errors.add(where, f"type {row['type']!r} not in {INSTITUTION_TYPES}")
            if row["city_id"] and cities is not None and row["city_id"] not in cities:
                errors.add(where, f"city_id {row['city_id']!r} is not in geo.csv")


# --------------------------------------------------------------------------------------------
# value tables
# --------------------------------------------------------------------------------------------

def _load_checks(root: Path, errors: _Errors, needed: bool) -> dict[tuple[str, str], tuple[str, float, float]]:
    path = root / "checks.csv"
    if not path.exists():
        if needed:
            errors.add("checks.csv", "file is missing (plausibility ranges, plan 02 §9)")
        return {}
    df = _read(path, errors, CHECKS_COLUMNS, "checks.csv")
    out: dict[tuple[str, str], tuple[str, float, float]] = {}
    if df is None:
        return out
    for i, row in df.iterrows():
        where = f"checks.csv:{_line(i)}"
        try:
            lo, hi = float(row["min"]), float(row["max"])
        except ValueError:
            errors.add(where, "min and max must be numbers")
            continue
        if not (math.isfinite(lo) and math.isfinite(hi)) or lo > hi:
            errors.add(where, f"min {row['min']} must be <= max {row['max']} and finite")
            continue
        if row["unit"] not in UNITS:
            errors.add(where, f"unit {row['unit']!r} is not a known unit")
        key = (row["table"], row["metric"])
        if key in out:
            errors.add(where, f"duplicate check for {key}")
        out[key] = (row["unit"], lo, hi)
    return out


def _valid_ids(loaded: dict[str, pd.DataFrame]) -> dict[str, set[str] | None]:
    """Valid ids per geo level and per catalogue key; None = cannot be checked."""
    def ids(name: str) -> set[str] | None:
        return set(loaded[name][CATALOGUE_ID_COLUMN[name]]) if name in loaded else None
    regions = set(loaded["cantons"]["great_region"]) if "cantons" in loaded else None
    countries = ids("countries")
    valid: dict[str, set[str] | None] = {
        "city": ids("geo"), "canton": ids("cantons"), "region": regions,
        **{col: ids(name) for col, name in KEY_CATALOGUE.items()},
    }
    # set last: KEY_CATALOGUE also has a "country" entry, which would otherwise drop CH
    valid["country"] = (countries | {"CH"}) if countries is not None else None
    return valid


def _check_value_table(root: Path, table_id: str, keys: list[str], sources: set[str],
                       valid: dict[str, set[str] | None],
                       checks: dict[tuple[str, str], tuple[str, float, float]], errors: _Errors) -> None:
    name = f"tables/{table_id}.csv"
    df = _read(root / name, errors, [*keys, *STANDARD_COLUMNS], name)
    if df is None:
        return
    dup_cols = [*keys, "metric", "stat", "period"]
    for i in df[df.duplicated(dup_cols, keep="first")].index:
        errors.add(f"{name}:{_line(i)}", f"duplicate ({', '.join(dup_cols)})")
    for i, row in df.iterrows():
        where = f"{name}:{_line(i)}"
        _check_row(where, row, keys, sources, valid, errors)
        chk = checks.get((table_id, row["metric"]))
        value = _to_float(row["value"])
        if chk is not None and value is not None:
            unit, lo, hi = chk
            if row["unit"] != unit:
                errors.add(where, f"unit {row['unit']!r} differs from checks.csv ({unit!r}) for {row['metric']}")
            if not lo <= value <= hi:
                errors.add(where, f"{row['metric']} = {value:g} outside plausible range [{lo:g}, {hi:g}]")


def _to_float(text: str) -> float | None:
    try:
        v = float(text)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


def _check_row(where: str, row: pd.Series, keys: list[str], sources: set[str],
               valid: dict[str, set[str] | None], errors: _Errors) -> None:
    if not row["metric"].strip():
        errors.add(where, "metric is empty")
    if row["stat"] not in STATS:
        errors.add(where, f"stat {row['stat']!r} not in {STATS}")
    if row["unit"] not in UNITS:
        errors.add(where, f"unit {row['unit']!r} not in {UNITS}")
    if row["quality"] not in QUALITIES:
        errors.add(where, f"quality {row['quality']!r} not in {QUALITIES}")
    if not (PERIOD_RE.match(row["period"]) or row["period"] == tables.LONG_RUN):
        errors.add(where, f"period {row['period']!r} is not YYYY, YYYY-MM or long_run")
    if _to_float(row["value"]) is None:
        errors.add(where, f"value {row['value']!r} is empty or not a finite number")
    if row["source_id"] not in sources:
        errors.add(where, f"source_id {row['source_id']!r} is not in sources.csv")
    if (row["quality"] == "placeholder") != (row["source_id"] == PLACEHOLDER_SOURCE_ID):
        errors.add(where, "quality=placeholder and source_id=placeholder must go together")
    for col in keys:
        if not row[col].strip():
            errors.add(where, f"key {col} is empty")
    _check_ids(where, row, keys, valid, errors)


def _check_ids(where: str, row: pd.Series, keys: list[str], valid: dict[str, set[str] | None],
               errors: _Errors) -> None:
    if "geo_level" in keys and "geo_code" in keys:
        level, code = row["geo_level"], row["geo_code"]
        if level not in GEO_LEVELS:
            errors.add(where, f"geo_level {level!r} not in {GEO_LEVELS}")
        elif valid.get(level) is not None and code not in valid[level]:
            errors.add(where, f"geo_code {code!r} is not a known {level}")
    for col in keys:
        ids = valid.get(col) if col in KEY_CATALOGUE else None
        if ids is not None and row[col] not in ids and row[col] != tables.WILDCARD:
            errors.add(where, f"{col} {row[col]!r} is not in its catalogue table")


# --------------------------------------------------------------------------------------------
# entry points
# --------------------------------------------------------------------------------------------

def validate(directory: str | Path) -> list[str]:
    """All validation errors of a reference-data folder (empty list = valid)."""
    root = Path(directory)
    errors = _Errors()
    sources = _check_sources(root, errors)
    cat = _check_catalog(root, errors)
    loaded = _check_catalogue_tables(root, sources, errors)
    value_tables = []
    if cat is not None:
        for _, row in cat.iterrows():
            if row["metrics"] != "catalogue" and (root / row["file"]).exists():
                value_tables.append((row["table_id"], [k for k in row["key_columns"].split(";") if k]))
    checks = _load_checks(root, errors, needed=bool(value_tables))
    valid = _valid_ids(loaded)
    for table_id, keys in value_tables:
        _check_value_table(root, table_id, keys, sources, valid, checks, errors)
    return errors.items


LEVEL_ORDER = ("exact", "city", "canton", "region", "country", "wildcard")
AGE_GROUP_DEFAULT_KEY = {"child_0_18": "child", "young_adult_19_25": "young_adult", "adult_26_plus": "adult"}


def _cell(fn: Callable[[], RefValue]) -> str:
    """Fallback level of a resolved value, or ``MISSING``."""
    try:
        return fn().fallback_level
    except ReferenceMissing:
        return "MISSING"


def _worst(levels: list[str]) -> str:
    """One cell for several probes: MISSING if any is, else the distinct levels in order."""
    if "MISSING" in levels:
        return "MISSING"
    return "/".join(sorted(set(levels), key=LEVEL_ORDER.index))


def coverage_report(directory: str | Path) -> str:
    """Markdown coverage report (plan 02 §9); deterministic, no timestamps."""
    root = Path(directory)
    lines = ["# Reference data coverage report", "",
             "Generated by `python -m fintwin.reference.validate`. Cell = fallback level used "
             "(exact, city, canton, region, country, wildcard) or MISSING.", ""]
    with use_reference_dir(root):
        cantons = catalog.catalogue_ids("cantons")
        cfg = catalog.load_config()
        lines += _section_rents(catalog.catalogue_ids("geo"))
        lines += _section_health(cantons)
        lines += _section_tax(cantons, float(cfg["coverage_probe_gross_income_chf"]))
        lines += _section_graduates(catalog.catalogue_ids("fields_of_study"))
        lines += _section_occupations(catalog.catalogue_ids("occupations"))
        lines += _section_quality(root)
    return "\n".join(lines) + "\n"


def _grid(title: str, rows: list[str], cols: tuple[str, ...], cell: Callable[[str, str], str],
          note: str) -> list[str]:
    out = [f"## {title}", "", note, ""]
    if not rows:
        return [*out, "_No catalogue entries available._", ""]
    out += [f"| id | {' | '.join(cols)} |", "|---|" + "---|" * len(cols)]
    counts: Counter[str] = Counter()
    for r in rows:
        cells = [cell(r, c) for c in cols]
        counts.update(cells)
        out.append(f"| {r} | {' | '.join(cells)} |")
    out += ["", "Summary: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())), ""]
    return out


def _section_rents(cities: list[str]) -> list[str]:
    def cell(city: str, rooms: str) -> str:
        return _cell(lambda: lookup("rents", "net_rent_monthly", ["median", "mean"],
                                    {"rooms": rooms}, GeoKey("city", city)))
    return _grid("Rents by city and rooms", cities, COVERAGE_ROOMS, cell,
                 "`rents.net_rent_monthly` (median, then mean), geography city -> canton -> region -> CH.")


def _premium_regions(canton: str) -> list[str]:
    """Premium regions of a canton found in the data: ``geo.csv`` cities and ``health_insurance`` rows."""
    regions = {r["premium_region"] for r in catalog.load_catalogue_table("geo").to_dict("records")
               if r["canton"] == canton}
    if tables.has_table("health_insurance"):
        df = tables.load_table("health_insurance")
        regions |= set(df.loc[df["canton"] == canton, "premium_region"]) - {tables.WILDCARD}
    return sorted(regions) or [tables.WILDCARD]


def _section_health(cantons: list[str]) -> list[str]:
    deductibles = catalog.load_config_file("profile_defaults")["health_deductible_chf"]

    def cell(canton: str, age_group: str) -> str:
        deductible = str(deductibles[AGE_GROUP_DEFAULT_KEY[age_group]])
        return _worst([
            _cell(lambda r=region: lookup(
                "health_insurance", "premium_monthly", "mean",
                {"canton": canton, "premium_region": r, "age_group": age_group,
                 "deductible_chf": deductible, "insurance_model": "standard"}))
            for region in _premium_regions(canton)
        ])
    return _grid("Health insurance by canton and age group", cantons, COVERAGE_AGE_GROUPS, cell,
                 "`health_insurance.premium_monthly` (mean), default deductible per age group from "
                 "`profile_defaults.json`, model `standard`, every premium region of the canton "
                 "(several levels are joined with `/`).")


def _section_tax(cantons: list[str], probe: float) -> list[str]:
    def cell(canton: str, household: str) -> str:
        return _cell(lambda: interpolate("income_tax", "effective_tax_rate", "gross_income_chf_year",
                                         probe, {"household": household}, GeoKey("canton", canton)))
    return _grid("Income tax by canton and household", cantons, COVERAGE_HOUSEHOLDS, cell,
                 f"`income_tax.effective_tax_rate` interpolated at gross income CHF {probe:,.0f}.")


def _section_graduates(fields: list[str]) -> list[str]:
    def cell(field: str, degree: str) -> str:
        return _cell(lambda: lookup("salaries_graduates", "gross_annual_salary_fte", "median",
                                    {"degree_level": degree, "field_id": field, "years_after": "1"}))
    return _grid("Graduate salaries by field and degree", fields, COVERAGE_DEGREES, cell,
                 "`salaries_graduates.gross_annual_salary_fte` (median), `years_after = 1`.")


def _section_occupations(occupations: list[str]) -> list[str]:
    def cell(occ: str, _col: str) -> str:
        return _cell(lambda: lookup("salaries_occupations", "gross_monthly_salary_fte", "median",
                                    {"occupation_id": occ, "age_band": "all"}, GeoKey("country", "CH")))
    return _grid("Occupation salaries for CH", occupations, ("CH",), cell,
                 "`salaries_occupations.gross_monthly_salary_fte` (median), country CH, `age_band = all`.")


def _section_quality(root: Path) -> list[str]:
    out = ["## Placeholder and estimate rows per table", "", "| table | placeholder | estimate |", "|---|---|---|"]
    tdir = root / "tables"
    found = False
    for path in sorted(tdir.glob("*.csv")) if tdir.exists() else []:
        if path.stem in CATALOGUE_TABLES:
            continue
        df = read_csv_strings(path)
        if "quality" not in df.columns:
            continue
        found = True
        q = df["quality"].value_counts()
        out.append(f"| {path.stem} | {int(q.get('placeholder', 0))} | {int(q.get('estimate', 0))} |")
    if not found:
        out.append("| _no value tables yet_ | 0 | 0 |")
    return [*out, ""]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m fintwin.reference.validate", description=__doc__)
    parser.add_argument("--dir", type=Path, default=None, help="reference-data folder (default: env/auto)")
    parser.add_argument("--coverage-out", type=Path, default=None,
                        help="coverage report path (default: <dir>/coverage-report.md)")
    parser.add_argument("--no-coverage", action="store_true", help="skip the coverage report")
    args = parser.parse_args(argv)
    root = (args.dir or catalog.reference_dir()).resolve()
    errors = validate(root)
    for err in errors:
        print(f"ERROR {err}", file=sys.stderr)
    if not args.no_coverage:
        out = args.coverage_out or root / "coverage-report.md"
        out.write_text(coverage_report(root), encoding="utf-8")
        print(f"coverage report written to {out}")
    print(f"{len(errors)} error(s) in {root}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
