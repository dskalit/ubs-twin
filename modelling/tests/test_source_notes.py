"""Source locators in traces and assumptions (plan 07 §B): every reference input says where to find its number in
the official publication, and salary traces list the published quartiles."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from fintwin.engine.trace import NOTE_MAX_CHARS, TraceInput, clip_note, published_inputs, ref_input
from fintwin.reference.catalog import GeoKey
from fintwin.reference.lookup import LogNormalRef, distribution, interpolate, lookup, value_at

TABLES = Path(__file__).resolve().parents[2] / "reference-data" / "tables"
QUARTILES = ("published 25th percentile", "published median", "published 75th percentile")


def walk_inputs(node):
    """Every trace input (dict with name/value/origin) anywhere in the result."""
    if isinstance(node, dict):
        if {"name", "value", "origin"} <= node.keys():
            yield node
        for v in node.values():
            yield from walk_inputs(v)
    elif isinstance(node, list):
        for v in node:
            yield from walk_inputs(v)


def table_rows(table: str) -> list[dict]:
    with open(TABLES / f"{table}.csv", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


# ---- RefValue.note and the trace helpers ----------------------------------------------------------

def test_lookup_carries_the_note_of_the_row_and_uprating_keeps_it():
    ref = lookup("salaries_graduates", "gross_annual_salary_fte", "median",
                 {"degree_level": "master_uni", "field_id": "economics_management", "years_after": "1"})
    assert ref.note.startswith("FSO EHA su-d-15.11.03.17 sheet") and "'Median'" in ref.note
    assert value_at(ref, "2027-09", "wage").note == ref.note


def test_interpolated_value_joins_the_notes_of_the_two_base_rows():
    keys = {"household": "single"}
    ref = interpolate("income_tax", "effective_tax_rate", "gross_income_chf_year", 75_000, keys, GeoKey("canton", "ZH"))
    assert ref.note and ref.note.count(" | ") <= 1
    assert interpolate("income_tax", "effective_tax_rate", "gross_income_chf_year", 1_000_000, keys,
                       GeoKey("canton", "ZH")).note  # above the grid: the last row's note


def test_clip_note_truncates_to_400_characters_with_an_ellipsis():
    assert clip_note("") is None and clip_note(None) is None and clip_note("  ") is None
    assert clip_note("short") == "short"
    long = clip_note("x" * 1000)
    assert len(long) == NOTE_MAX_CHARS and long.endswith("…")


def test_ref_input_has_source_note_and_overrides():
    ref = lookup("salaries_graduates", "gross_annual_salary_fte", "median",
                 {"degree_level": "master_uni", "field_id": "economics_management", "years_after": "1"})
    i = ref_input("x", ref, value=0.2, unit="ratio", fallback_level="region", quality="estimate")
    assert i.source_note and i.fallback_level == "region" and i.quality == "estimate" and i.value == 0.2
    assert ref_input("x", ref).source_note == clip_note(ref.note)


def test_published_inputs_list_quartiles_of_graduate_and_occupation_tables():
    grad = distribution("salaries_graduates", "gross_annual_salary_fte",
                        {"degree_level": "master_uni", "field_id": "economics_management", "years_after": "5"})
    out = published_inputs("graduate salary, 5 years after graduation", grad)
    assert [i.name.split(" (")[0] for i in out] == list(QUARTILES)
    assert [i.value for i in out] == [r.value for r in sorted(grad.refs, key=lambda r: r.value)]
    assert all(i.source_id and i.source_note and i.origin == "reference" for i in out)
    occ = distribution("salaries_occupations", "gross_monthly_salary_fte",
                       {"occupation_id": "software_developer", "age_band": "all"})
    assert len(published_inputs("software developer", occ)) == 3


def test_published_inputs_without_quartiles_list_only_the_median_and_say_so():
    ref = lookup("salaries_graduates", "gross_annual_salary_fte", "median",
                 {"degree_level": "master_uni", "field_id": "economics_management", "years_after": "1"})
    dist = LogNormalRef(mu=0.0, sigma=0.3, refs=(ref,), quality=ref.quality, spread_sourced=False)
    out = published_inputs("graduate salary", dist)
    assert [i.name for i in out] == ["published median (graduate salary)",
                                     "published quartiles (graduate salary)"]
    assert out[0].value == ref.value and out[1].value == "not in the table" and out[1].source_note
    assert not any(isinstance(i.value, float) and i.name.startswith("published 25th") for i in out)


# ---- the example result -----------------------------------------------------------------------------

@pytest.mark.integration
def test_reference_inputs_of_the_example_result_have_a_source_note(example_result):
    inputs = [i for i in walk_inputs(example_result) if i["origin"] in ("reference", "rule") and i["source_id"]]
    assert len(inputs) > 100
    missing = {(i["source_id"], i["name"]) for i in inputs if not i["source_note"]}
    # rows whose notes are empty in the table are the only allowed exceptions (none today)
    assert not missing, sorted(missing)[:10]
    assert all(len(i["source_note"]) <= NOTE_MAX_CHARS for i in inputs)


@pytest.mark.integration
def test_non_reference_inputs_have_no_note_or_null(example_result):
    for i in walk_inputs(example_result):
        assert "source_note" in i
        if i["origin"] in ("profile", "user", "config"):
            assert i["source_note"] is None


@pytest.mark.integration
def test_assumptions_with_a_source_id_have_a_source_note(example_result):
    rows = example_result["assumptions"]
    assert rows and all("source_note" in a for a in rows)
    assert all(a["source_note"] for a in rows if a["source_id"] and a["origin"] in ("reference", "rule"))


@pytest.mark.integration
def test_salary_traces_list_the_published_quartiles(example_result):
    graduate, occupation = set(), set()
    for i in walk_inputs(example_result):
        if not i["name"].startswith("published "):
            continue
        assert i["origin"] == "reference" and i["source_id"] and i["source_note"]
        (graduate if "graduate salary" in i["name"] else occupation).add(i["name"])
    for years in (1, 5):
        for stat in QUARTILES:
            assert f"{stat} (graduate salary, {years} {'year' if years == 1 else 'years'} after graduation)" in graduate
    assert any(n.startswith("published 25th percentile") for n in occupation)
    assert any(n.startswith("published 75th percentile") for n in occupation)


def test_every_salary_row_of_the_tables_has_quartiles_and_notes():
    """The tables behind the salary traces: p25, median and p75 exist for every group, notes are never empty."""
    for table, metric, keys in (("salaries_graduates", "gross_annual_salary_fte", ("degree_level", "field_id", "years_after")),
                                ("salaries_occupations", "gross_monthly_salary_fte", ("occupation_id", "geo_code", "age_band"))):
        groups: dict[tuple, set] = {}
        for r in table_rows(table):
            if r["metric"] != metric:
                continue
            assert r["notes"].strip(), (table, r)
            groups.setdefault(tuple(r[k] for k in keys) + (r["period"],), set()).add(r["stat"])
        assert all({"p25", "median", "p75"} <= s for s in groups.values()), table


def test_trace_input_default_has_no_note():
    assert TraceInput("a", 1.0, "CHF", "user").source_note is None
