"""Validator: one test per error type on a copy of the fixture folder (plan 02 §9, plan 06 §8)."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from fintwin.reference import validate as V

REPO_ROOT = Path(__file__).resolve().parents[2]


def read(path: Path) -> list[list[str]]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.reader(fh))


def write(path: Path, rows: list[list[str]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        csv.writer(fh, lineterminator="\n").writerows(rows)


def edit(path: Path, fn) -> None:
    """Apply ``fn(header, rows)`` (mutating) to a CSV."""
    rows = read(path)
    header, body = rows[0], rows[1:]
    fn(header, body)
    write(path, [header, *body])


def col(header: list[str], name: str) -> int:
    return header.index(name)


def errors_of(root: Path) -> list[str]:
    return V.validate(root)


def assert_one_error(root: Path, *needles: str) -> None:
    errs = errors_of(root)
    assert errs, "expected at least one error"
    joined = "\n".join(errs)
    for needle in needles:
        assert needle in joined, f"{needle!r} not in:\n{joined}"


@pytest.fixture
def root(reference_copy: Path) -> Path:
    return reference_copy


def test_fixture_folder_is_valid(reference_dir):
    assert V.validate(reference_dir) == []


# ---- sources.csv ----------------------------------------------------------------------------

@pytest.mark.parametrize("column", ["url", "retrieved", "license"])
def test_source_missing_url_retrieved_or_license(root, column):
    def f(h, rows):
        rows[1][col(h, column)] = ""
    edit(root / "sources.csv", f)
    assert_one_error(root, "sources.csv:3", column)


def test_placeholder_source_is_exempt_from_url_retrieved_license(root):
    rows = read(root / "sources.csv")
    placeholder = rows[1]
    h = rows[0]
    assert placeholder[0] == "placeholder"
    assert placeholder[col(h, "url")] == placeholder[col(h, "retrieved")] == ""
    assert errors_of(root) == []


def test_source_bad_date_slug_duplicate_and_missing_placeholder(root):
    def f(h, rows):
        rows[1][col(h, "retrieved")] = "15.01.2026"
    edit(root / "sources.csv", f)
    assert_one_error(root, "not a YYYY-MM-DD date")

    def g(h, rows):
        rows[1][0] = "Fixture Src"
    edit(root / "sources.csv", g)
    assert_one_error(root, "not a lowercase slug")

    def d(h, rows):
        rows.append(list(rows[1]))
    edit(root / "sources.csv", d)
    assert_one_error(root, "duplicate source_id")

    def p(h, rows):
        del rows[0]
    edit(root / "sources.csv", p)
    assert_one_error(root, "'placeholder' is missing")


def test_sources_wrong_columns(root):
    def f(h, rows):
        h[0], h[1] = h[1], h[0]
    edit(root / "sources.csv", f)
    assert_one_error(root, "sources.csv", "columns are")


@pytest.mark.parametrize("filename", ["sources.csv", "tables/rents.csv", "catalog.csv"])
@pytest.mark.parametrize("delta", [-1, 1])
def test_rows_must_have_exactly_the_header_field_count(root, filename, delta):
    path = root / filename
    rows = read(path)
    rows[2] = rows[2][:-1] if delta < 0 else [*rows[2], "extra"]
    write(path, rows)
    assert_one_error(root, filename, "exactly as many fields as the header")


def test_new_units_chf_hour_and_years_are_accepted(root):
    def f(h, rows):
        rows[0][col(h, "unit")] = "CHF/hour"
    edit(root / "checks.csv", f)
    def g(h, rows):
        rows.append(["rents", "typical_age", "years", "0", "100"])
    edit(root / "checks.csv", g)
    assert [e for e in V.validate(root) if "not a known unit" in e] == []


# ---- catalog.csv ----------------------------------------------------------------------------

def test_catalog_unknown_status(root):
    def bad_status(h, rows):
        rows[5][col(h, "status")] = "finished"
    edit(root / "catalog.csv", bad_status)
    assert_one_error(root, "status 'finished'")


def test_catalog_done_but_file_missing(root):
    (root / "tables" / "rents.csv").unlink()
    assert_one_error(root, "rents: status is 'done' but tables/rents.csv is missing")


def test_catalog_planned_but_file_present(root):
    (root / "tables" / "tuition.csv").write_text("anything\n", encoding="utf-8")
    assert_one_error(root, "tuition: tables/tuition.csv exists but status is still 'planned'")


def test_catalog_duplicate_and_wrong_file(root):
    def dup(h, rows):
        rows.append(list(rows[0]))
        rows[1][col(h, "file")] = "tables/other.csv"
    edit(root / "catalog.csv", dup)
    assert_one_error(root, "duplicate table_id", "expected 'tables/")


# ---- value tables: structure ----------------------------------------------------------------

RENTS = "tables/rents.csv"


def rents_row(h, rows, **over):
    row = list(rows[0])
    for k, v in over.items():
        row[col(h, k)] = v
    return row


def test_columns_in_wrong_order_or_missing(root):
    def swap(h, rows):
        i, j = col(h, "stat"), col(h, "metric")
        h[i], h[j] = h[j], h[i]
    edit(root / RENTS, swap)
    assert_one_error(root, "tables/rents.csv", "names and order")


def test_missing_standard_column(root):
    def drop(h, rows):
        i = col(h, "quality")
        del h[i]
        for r in rows:
            del r[i]
    edit(root / RENTS, drop)
    assert_one_error(root, "tables/rents.csv", "columns are")


def test_keys_not_matching_catalog_key_columns(root):
    def rename(h, rows):
        h[col(h, "rooms")] = "room_count"
    edit(root / RENTS, rename)
    assert_one_error(root, "tables/rents.csv", "expected ['geo_level', 'geo_code', 'rooms'")


@pytest.mark.parametrize(("column", "bad", "needle"), [
    ("stat", "average", "stat 'average'"),
    ("unit", "CHF per month", "unit 'CHF per month'"),
    ("quality", "good", "quality 'good'"),
    ("period", "last year", "period 'last year'"),
    ("period", "2023-13", "period '2023-13'"),
    ("metric", "", "metric is empty"),
    ("source_id", "unknown_src", "source_id 'unknown_src' is not in sources.csv"),
])
def test_enum_and_reference_errors(root, column, bad, needle):
    def f(h, rows):
        rows[0][col(h, column)] = bad
    edit(root / RENTS, f)
    assert_one_error(root, "tables/rents.csv:2", needle)


@pytest.mark.parametrize("bad", ["", "nan", "inf", "-inf", "abc", "1,5"])
def test_value_must_be_a_finite_number(root, bad):
    def f(h, rows):
        rows[0][col(h, "value")] = bad
    edit(root / RENTS, f)
    assert_one_error(root, "tables/rents.csv:2", "not a finite number")


def test_duplicate_key_metric_stat_period(root):
    def f(h, rows):
        rows.append(list(rows[0]))
    edit(root / RENTS, f)
    errs = errors_of(root)
    assert any("tables/rents.csv:17" in e and "duplicate" in e for e in errs)


def test_same_keys_with_other_period_or_stat_are_not_duplicates(root):
    assert not [e for e in errors_of(root) if "duplicate" in e]


def test_placeholder_quality_and_source_must_go_together(root):
    def f(h, rows):
        rows[0][col(h, "quality")] = "placeholder"   # source is still fixture_src
    edit(root / RENTS, f)
    assert_one_error(root, "quality=placeholder and source_id=placeholder must go together")


def test_placeholder_rows_with_placeholder_source_are_valid(root):
    rows = read(root / RENTS)
    assert any(r[-3] == "placeholder" and r[-2] == "placeholder" for r in rows[1:])
    assert errors_of(root) == []


# ---- value tables: ids ----------------------------------------------------------------------

@pytest.mark.parametrize(("column", "bad", "needle"), [
    ("geo_level", "town", "geo_level 'town'"),
    ("geo_code", "atlantis", "geo_code 'atlantis' is not a known city"),
])
def test_unknown_geo(root, column, bad, needle):
    def f(h, rows):
        rows[0][col(h, column)] = bad
    edit(root / RENTS, f)
    assert_one_error(root, needle)


def test_unknown_canton_region_and_country_codes(root):
    def f(h, rows):
        rows[3][col(h, "geo_code")] = "XX"      # canton row
        rows[12][col(h, "geo_code")] = "CH99"   # region row
    edit(root / RENTS, f)
    assert_one_error(root, "geo_code 'XX' is not a known canton", "geo_code 'CH99' is not a known region")


def test_unknown_field_id_and_wildcard_allowed(root):
    def f(h, rows):
        rows[0][col(h, "field_id")] = "astrology"
    edit(root / "tables" / "salaries_graduates.csv", f)
    assert_one_error(root, "field_id 'astrology' is not in its catalogue table")
    assert not [e for e in V.validate(root) if "'all'" in e]  # field_id 'all' rows are fine


def test_unknown_canton_in_value_table(root):
    def f(h, rows):
        rows[0][col(h, "canton")] = "ZZ"
    edit(root / "tables" / "health_insurance.csv", f)
    assert_one_error(root, "canton 'ZZ' is not in its catalogue table")


def test_unknown_institution_in_value_table(root):
    header = ["institution_id", "level", "student_origin", "metric", "stat", "value", "unit", "period",
              "source_id", "quality", "notes"]
    good = ["unil", "master", "resident", "fee_per_semester", "value", "580", "CHF/semester", "2024",
            "fixture_src", "official", ""]
    bad = ["hogwarts", "master", "resident", "fee_per_semester", "value", "580", "CHF/semester", "2024",
           "fixture_src", "official", ""]
    write(root / "tables" / "tuition.csv", [header, good])
    def done(h, rows):
        for r in rows:
            if r[0] == "tuition":
                r[col(h, "status")] = "done"
    edit(root / "catalog.csv", done)
    assert V.validate(root) == []
    write(root / "tables" / "tuition.csv", [header, good, bad])
    assert_one_error(root, "institution_id 'hogwarts' is not in its catalogue table")


# ---- plausibility ranges (checks.csv) -------------------------------------------------------

def test_value_outside_plausible_range(root):
    def f(h, rows):
        rows[0][col(h, "value")] = "9000"
    edit(root / RENTS, f)
    assert_one_error(root, "tables/rents.csv:2", "net_rent_monthly = 9000 outside plausible range [200, 6000]")


def test_unit_must_match_checks_csv(root):
    def f(h, rows):
        rows[0][col(h, "unit")] = "CHF/year"
    edit(root / RENTS, f)
    assert_one_error(root, "differs from checks.csv")


def test_checks_csv_missing_or_malformed(root):
    (root / "checks.csv").rename(root / "checks.bak")
    assert_one_error(root, "checks.csv: file is missing")
    (root / "checks.bak").rename(root / "checks.csv")

    def f(h, rows):
        rows[0][col(h, "min")] = "9999999"
    edit(root / "checks.csv", f)
    assert_one_error(root, "checks.csv:2", "must be <=")


# ---- catalogue tables -----------------------------------------------------------------------

def test_catalogue_duplicate_id_unknown_source_and_bad_id(root):
    def f(h, rows):
        rows.append(list(rows[0]))          # duplicate of the first id
        rows[1][col(h, "source_id")] = "nowhere"
        rows[1][col(h, "field_id")] = "Not An Id"
    edit(root / "tables" / "fields_of_study.csv", f)
    assert_one_error(root, "duplicate field_id", "source_id 'nowhere'", "field_id 'Not An Id' has an invalid format")


def test_geo_links_to_cantons_and_great_region(root):
    def f(h, rows):
        rows[0][col(h, "canton")] = "XX"
        rows[1][col(h, "great_region")] = "CH01"   # winterthur is in ZH = CH04
    edit(root / "tables" / "geo.csv", f)
    assert_one_error(root, "canton 'XX' is not in cantons.csv", "differs from cantons.csv (CH04)")


def test_geo_alias_must_not_match_two_cities(root):
    def f(h, rows):
        rows[1][col(h, "aliases")] = "Winterthur;Zürich"
    edit(root / "tables" / "geo.csv", f)
    assert_one_error(root, "alias 'Zürich' also matches city 'zurich'")


def test_canton_great_region_and_isco_and_institution_checks(root):
    def c(h, rows):
        rows[0][col(h, "great_region")] = "CH09"
    edit(root / "tables" / "cantons.csv", c)
    assert_one_error(root, "great_region 'CH09' not CH01-CH07")

    def o(h, rows):
        rows[0][col(h, "isco08_code")] = "25"
    edit(root / "tables" / "occupations.csv", o)
    assert_one_error(root, "isco08_code '25' is not 4 digits")

    def i(h, rows):
        rows[0][col(h, "type")] = "school"
        rows[1][col(h, "city_id")] = "gotham"
    edit(root / "tables" / "institutions.csv", i)
    assert_one_error(root, "type 'school'", "city_id 'gotham' is not in geo.csv")


def test_institution_with_empty_city_is_allowed(root):
    def i(h, rows):
        rows[0][col(h, "city_id")] = ""
    edit(root / "tables" / "institutions.csv", i)
    assert V.validate(root) == []


# ---- coverage report and CLI ----------------------------------------------------------------

def test_coverage_report_on_fixtures(reference_dir):
    text = V.coverage_report(reference_dir)
    assert "| zurich | country | country | city | city |" in text      # shared flat/1 via 'all'/country, 2 and 3 city
    assert "| winterthur | country | country | canton | canton |" in text
    assert "| bern | country | country | country | region |" in text
    assert "| rents | 1 | 1 |" in text                                   # one placeholder, one estimate
    assert "| business_economics | MISSING | wildcard | exact |" in text
    # health: deductible per age group from profile_defaults.json, premium regions found in the data
    assert "| ZH | MISSING | MISSING | wildcard |" in text
    assert V.coverage_report(reference_dir) == text                     # deterministic


def test_main_exit_codes_and_report_files(root, tmp_path, capsys):
    out = tmp_path / "coverage.md"
    assert V.main(["--dir", str(root), "--coverage-out", str(out)]) == 0
    assert out.read_text(encoding="utf-8").startswith("# Reference data coverage report")

    (root / "tables" / "rents.csv").unlink()
    out2 = tmp_path / "other.md"
    assert V.main(["--dir", str(root), "--coverage-out", str(out2)]) == 1
    assert "ERROR" in capsys.readouterr().err and out2.exists()

    assert V.main(["--dir", str(root), "--no-coverage"]) == 1


def test_validator_survives_missing_files(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    errs = V.validate(empty)
    assert any("sources.csv" in e for e in errs) and any("catalog.csv" in e for e in errs)
    assert V.coverage_report(empty).startswith("# Reference data coverage report")


# ---- the real reference-data folder (plan 06 §8) ---------------------------------------------

def test_real_reference_data_is_valid_and_report_is_regenerated(monkeypatch, tmp_path):
    monkeypatch.delenv("FINTWIN_REFERENCE_DIR", raising=False)
    root = REPO_ROOT / "reference-data"
    errors = V.validate(root)
    assert errors == [], "\n".join(errors)
    out = tmp_path / "coverage-report.md"   # tests never touch tracked files
    assert V.main(["--dir", str(root), "--coverage-out", str(out)]) == 0
    assert out.read_text(encoding="utf-8").startswith("# Reference data coverage report")


def test_real_catalogue_tables_have_the_ids_of_plan_02_section_4(monkeypatch):
    from fintwin.reference.catalog import catalogue_ids, use_reference_dir

    with use_reference_dir(REPO_ROOT / "reference-data"):
        assert catalogue_ids("geo") == ("zurich geneva basel lausanne bern winterthur lucerne st_gallen lugano "
                                        "biel_bienne fribourg neuchatel zug chur sion").split()
        assert len(catalogue_ids("cantons")) == 26
        assert sorted(catalogue_ids("fields_of_study")) == sorted((
            "business_economics law medicine_pharmacy health_nursing engineering computer_science "
            "natural_sciences mathematics_statistics architecture_construction humanities social_sciences "
            "education_teaching arts_design_music agriculture_environment interdisciplinary_other").split())
        assert sorted(catalogue_ids("occupations")) == sorted((
            "software_developer data_analyst mechanical_engineer civil_engineer electrician polymechanic "
            "carpenter commercial_employee accountant bank_relationship_manager marketing_specialist "
            "project_manager administrative_assistant customer_service_agent retail_sales_assistant cook "
            "hospitality_staff logistics_worker nurse physician_resident pharmacy_assistant social_worker "
            "childcare_worker primary_teacher secondary_teacher police_officer laboratory_technician architect "
            "graphic_designer lawyer_junior").split())
        assert sorted(catalogue_ids("institutions")) == sorted((
            "eth_zurich epfl uzh unige unil unibe unibas unifr unine unilu unisg usi zhaw hes_so fhnw bfh hslu "
            "supsi ost").split())


def test_real_aliases_cover_every_city_spelling_in_the_synthetic_data(monkeypatch):
    import pandas as pd
    from fintwin.reference.catalog import GeoKey, resolve_city, use_reference_dir

    data = REPO_ROOT / "Data" / "synthetic-profiles.csv"
    cities = pd.read_csv(data, dtype=str)[["city", "canton"]].drop_duplicates()
    with use_reference_dir(REPO_ROOT / "reference-data"):
        for city, canton in cities.itertuples(index=False):
            key = resolve_city(city)
            assert key.level == "city", city
            from fintwin.reference.catalog import geo_chain
            assert GeoKey("canton", canton) in geo_chain(key), (city, canton)


def test_ch_stays_a_valid_country_when_countries_catalogue_exists():
    """Regression: the catalogue spread in ``_valid_ids`` used to overwrite ``country`` and drop CH."""
    import pandas as pd

    valid = V._valid_ids({"countries": pd.DataFrame({"country": ["DE", "FR"]})})
    assert valid["country"] == {"DE", "FR", "CH"}
    assert V._valid_ids({})["country"] is None
