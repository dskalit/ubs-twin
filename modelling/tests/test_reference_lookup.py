"""Lookups, fallbacks, distributions, interpolation, uprating, citations (plan 02 §6, §7, §9)."""

from __future__ import annotations

import math

import pytest

from fintwin.reference import citation
from fintwin.reference.catalog import GeoKey, ReferenceMissing, catalogue_ids, geo_chain, resolve_city
from fintwin.reference.lookup import RefValue, distribution, interpolate, lookup, value_at

pytestmark = pytest.mark.usefixtures("reference_dir")

RENT = "net_rent_monthly"


def city(code: str) -> GeoKey:
    return GeoKey("city", code)


def codes(ref: RefValue) -> list[str]:
    return [code for code, _ in ref.warnings]


# ---- geography fallback ---------------------------------------------------------------------

def test_exact_city_hit_returns_latest_period_and_full_provenance():
    ref = lookup("rents", RENT, "median", {"rooms": "2"}, city("zurich"))
    assert ref.value == 1850 and ref.period == "2023"
    assert ref.fallback_level == "city" and ref.stat == "median"
    assert ref.unit == "CHF/month" and ref.table == "rents" and ref.metric == RENT
    assert ref.source_id == "fixture_src" and ref.quality == "official"
    assert ref.keys_dict() == {"rooms": "2", "geo_level": "city", "geo_code": "zurich"}
    assert ref.resolved_keys == tuple(sorted(ref.keys_dict().items())) and ref.warnings == ()
    assert ref.uprating_factor == 1.0


def test_city_falls_back_to_canton():
    ref = lookup("rents", RENT, "median", {"rooms": "2"}, city("winterthur"))
    assert (ref.value, ref.fallback_level) == (1500, "canton")
    assert ref.keys_dict()["geo_code"] == "ZH"
    assert codes(ref) == ["REFERENCE_FALLBACK"] and "canton ZH" in ref.warnings[0][1]
    assert lookup("rents", RENT, "median", {"rooms": "2"}, city("zurich")).warnings == ()


def test_canton_falls_back_to_region():
    ref = lookup("rents", RENT, "median", {"rooms": "3"}, city("bern"))
    assert (ref.value, ref.fallback_level) == (1700, "region")
    assert ref.keys_dict()["geo_code"] == "CH02"


def test_falls_back_to_country_and_missing_city_key_uses_canton_chain():
    ref = lookup("rents", RENT, ["median", "mean"], {"rooms": "2"}, city("st_gallen"))
    assert (ref.value, ref.fallback_level, ref.stat) == (1400, "country", "mean")
    # a canton key (e.g. a municipality outside geo.csv) walks canton -> region -> country
    ref = lookup("rents", RENT, "median", {"rooms": "3"}, GeoKey("canton", "BE"))
    assert ref.fallback_level == "region"


def test_geo_none_means_country_ch():
    assert lookup("rents", RENT, "mean", {"rooms": "2"}).keys_dict()["geo_code"] == "CH"


def test_geo_chain_order():
    assert geo_chain(city("lausanne")) == [city("lausanne"), GeoKey("canton", "VD"),
                                           GeoKey("region", "CH01"), GeoKey("country", "CH")]
    assert geo_chain(GeoKey("canton", "ZH"))[1:] == [GeoKey("region", "CH04"), GeoKey("country", "CH")]
    assert geo_chain(GeoKey("country", "DE")) == [GeoKey("country", "DE")]
    assert geo_chain(city("nowhere")) == [city("nowhere"), GeoKey("country", "CH")]


# ---- stat preference ------------------------------------------------------------------------

def test_stat_preference_list_is_tried_per_geography_level_geography_first():
    # Lausanne has only a city *mean*; the canton has a *median*: the finer geography wins.
    ref = lookup("rents", RENT, ["median", "mean"], {"rooms": "2"}, city("lausanne"))
    assert (ref.value, ref.stat, ref.fallback_level) == (1600, "mean", "city")
    only_median = lookup("rents", RENT, "median", {"rooms": "2"}, city("lausanne"))
    assert (only_median.value, only_median.fallback_level) == (1300, "canton")


def test_stat_order_decides_when_both_exist_at_one_level():
    assert lookup("rents", RENT, ["median", "mean"], {"rooms": "2"}, city("zurich")).stat == "median"
    assert lookup("rents", RENT, ["mean", "median"], {"rooms": "2"}, city("zurich")).stat == "mean"


# ---- wildcard keys --------------------------------------------------------------------------

def test_wildcard_key_used_when_exact_missing_and_flagged():
    ref = lookup("health_insurance", "premium_monthly", "mean",
                 {"canton": "ZH", "premium_region": "2", "age_group": "adult_26_plus",
                  "deductible_chf": "300", "insurance_model": "standard"})
    assert (ref.value, ref.fallback_level) == (420, "wildcard")
    assert ref.keys_dict()["premium_region"] == "all" and ref.keys_dict()["insurance_model"] == "all"
    assert codes(ref) == ["REFERENCE_FALLBACK"] and "premium_region" in ref.warnings[0][1]


def test_exact_key_beats_wildcard_row_and_non_geo_table_is_exact():
    ref = lookup("health_insurance", "premium_monthly", "mean",
                 {"canton": "ZH", "premium_region": "1", "age_group": "adult_26_plus",
                  "deductible_chf": "300", "insurance_model": "all"})
    assert (ref.value, ref.fallback_level) == (440, "exact")
    ref = lookup("salaries_graduates", "gross_annual_salary_fte", "median",
                 {"degree_level": "master_uni", "field_id": "business_economics", "years_after": "1"})
    assert (ref.value, ref.fallback_level) == (90000, "exact")


def test_wildcard_in_non_geo_table():
    ref = lookup("salaries_graduates", "gross_annual_salary_fte", "median",
                 {"degree_level": "bachelor_uni", "field_id": "computer_science", "years_after": "1"})
    assert (ref.value, ref.fallback_level) == (70000, "wildcard")


def test_exact_key_at_coarser_stat_beats_wildcard_with_preferred_stat():
    # country level: rooms=2 has only a mean; rooms=all has a median. Key specificity wins.
    ref = lookup("rents", RENT, ["median", "mean"], {"rooms": "2"}, GeoKey("country", "CH"))
    assert (ref.value, ref.stat) == (1400, "mean")
    ref = lookup("rents", RENT, "median", {"rooms": "2"}, GeoKey("country", "CH"))
    assert (ref.value, ref.fallback_level) == (1350, "wildcard") and ref.keys_dict()["rooms"] == "all"


def test_missing_key_in_request_only_matches_all():
    ref = lookup("rents", RENT, "median", {}, GeoKey("country", "CH"))
    assert ref.keys_dict()["rooms"] == "all"


# ---- period ---------------------------------------------------------------------------------

def test_period_latest_not_after_requested():
    keys = {"rooms": "2"}
    assert lookup("rents", RENT, "median", keys, city("zurich"), period="2022").value == 1750
    assert lookup("rents", RENT, "median", keys, city("zurich"), period="2022").period == "2021"
    assert lookup("rents", RENT, "median", keys, city("zurich"), period="2023-06").value == 1850
    assert lookup("rents", RENT, "median", keys, city("zurich")).value == 1850


def test_period_before_every_row_uses_earliest_later_period_and_warns():
    ref = lookup("rents", RENT, "median", {"rooms": "2"}, city("zurich"), period="2019")
    assert (ref.value, ref.period) == (1750, "2021")
    assert ref.keys_dict()["period"] == "2021" and ref.fallback_level == "city"
    assert codes(ref) == ["REFERENCE_FALLBACK"] and "earliest later period 2021" in ref.warnings[0][1]
    ok = lookup("rents", RENT, "median", {"rooms": "2"}, city("zurich"), period="2021")
    assert "period" not in ok.keys_dict() and ok.value == 1750 and ok.warnings == ()


def test_invalid_period_is_rejected():
    with pytest.raises(ValueError):
        lookup("rents", RENT, "median", {"rooms": "2"}, city("zurich"), period="last year")


def test_long_run_period_is_explicit():
    ref = lookup("macro", "annual_rate", "mean", {"series": "cpi_inflation"}, period="long_run")
    assert (ref.value, ref.period) == (0.012, "long_run")
    # default latest dated row, not long_run
    assert lookup("macro", "annual_rate", "value", {"series": "cpi_inflation"}).period == "2024"


# ---- placeholders, missing data, bad input ---------------------------------------------------

def test_placeholder_rows_keep_their_quality_and_source():
    ref = lookup("rents", RENT, "median", {"rooms": "room_in_shared_flat"}, city("lausanne"))
    assert (ref.value, ref.quality, ref.source_id, ref.fallback_level) == (600, "placeholder", "placeholder", "canton")


@pytest.mark.parametrize("args", [
    ("no_such_table", RENT, "median", {}),
    ("rents", "no_such_metric", "median", {"rooms": "2"}),
    ("rents", RENT, "p90", {"rooms": "2"}),
    ("tuition", "fee_per_semester", "value", {}),  # catalogued but not collected
])
def test_missing_data_raises_reference_missing(args):
    with pytest.raises(ReferenceMissing):
        lookup(*args, geo=city("zurich"))


def test_unknown_key_column_is_a_programming_error():
    with pytest.raises(ValueError, match="no key column"):
        lookup("rents", RENT, "median", {"bedrooms": "2"}, city("zurich"))


# ---- distribution ---------------------------------------------------------------------------

def test_distribution_from_quartiles():
    d = distribution("salaries_graduates", "gross_annual_salary_fte",
                     {"degree_level": "master_uni", "field_id": "business_economics", "years_after": "1"})
    assert d.mu == pytest.approx(math.log(90000))
    assert d.sigma == pytest.approx((math.log(100000) - math.log(80000)) / 1.349)
    assert d.spread_sourced and d.quality == "official" and len(d.refs) == 3
    assert d.median == pytest.approx(90000)


def test_distribution_from_p10_p90():
    d = distribution("salaries_graduates", "gross_annual_salary_fte",
                     {"degree_level": "master_uni", "field_id": "computer_science", "years_after": "1"})
    assert d.sigma == pytest.approx((math.log(120000) - math.log(70000)) / 2.563)
    assert d.spread_sourced


def test_distribution_median_only_uses_default_log_sd_and_says_so():
    d = distribution("salaries_graduates", "gross_annual_salary_fte",
                     {"degree_level": "bachelor_uni", "field_id": "computer_science", "years_after": "1"})
    assert d.sigma == pytest.approx(0.20) and not d.spread_sourced
    assert d.mu == pytest.approx(math.log(70000))


def test_distribution_quantiles_must_come_from_the_same_row_set_as_the_median():
    # Median exists only for field_id=all; p25/p75 exist only for field_id=business_economics: not mixed.
    d = distribution("salaries_graduates", "gross_annual_salary_fte",
                     {"degree_level": "bachelor_uni", "field_id": "business_economics", "years_after": "1"})
    assert len(d.refs) == 1 and d.refs[0].keys_dict()["field_id"] == "all"
    assert d.sigma == pytest.approx(0.20) and not d.spread_sourced
    assert d.refs[0].fallback_level == "wildcard" and codes(d.refs[0]) == ["REFERENCE_FALLBACK"]


def test_distribution_quantiles_must_have_the_same_period_as_the_median():
    # median 2023; its p25/p75 only exist for 2021: ignored
    d = distribution("salaries_graduates", "gross_annual_salary_fte",
                     {"degree_level": "master_uni", "field_id": "business_economics", "years_after": "5"})
    assert not d.spread_sourced and d.refs[0].period == "2023"


def test_distribution_period_argument_selects_the_row_set():
    keys = {"degree_level": "master_uni", "field_id": "business_economics", "years_after": "5"}
    d = distribution("salaries_graduates", "gross_annual_salary_fte", keys, period="2022")
    assert d.refs[0].period == "2023" and codes(d.refs[0]) == ["REFERENCE_FALLBACK"]  # nothing earlier: later


def test_distribution_quality_is_the_weakest_used():
    d = distribution("salaries_graduates", "gross_annual_salary_fte",
                     {"degree_level": "master_uni", "field_id": "business_economics", "years_after": "5"})
    assert d.quality == "estimate"


def test_distribution_spread_comes_from_the_same_geography_level_as_the_median():
    # Zurich city has a median for 3 rooms but no quartiles; the canton has quartiles. The spread is
    # not borrowed from the canton (it would mix levels): default sigma, flagged.
    d = distribution("rents", RENT, {"rooms": "3"}, city("zurich"))
    assert d.mu == pytest.approx(math.log(2200)) and not d.spread_sourced
    d = distribution("rents", RENT, {"rooms": "3"}, city("winterthur"))
    assert d.mu == pytest.approx(math.log(1900)) and d.spread_sourced
    assert d.sigma == pytest.approx((math.log(2300) - math.log(1600)) / 1.349)


def test_distribution_without_median_is_missing():
    with pytest.raises(ReferenceMissing):
        distribution("salaries_graduates", "gross_annual_salary_fte",
                     {"degree_level": "master_uni", "field_id": "computer_science", "years_after": "5"})


# ---- interpolation --------------------------------------------------------------------------

TAX = ("income_tax", "effective_tax_rate", "gross_income_chf_year")
ZH = GeoKey("canton", "ZH")


@pytest.mark.parametrize(("x", "expected"), [
    (60000, 0.125),     # between grid points
    (40000, 0.10),      # on a grid point
    (10000, 0.025),     # below the first point: towards 0 at 0
    (0, 0.0), (-500, 0.0),
    (80000, 0.15), (200000, 0.15),  # at / above the last point: last rate
])
def test_interpolation(x, expected):
    ref = interpolate(*TAX, x, {"household": "single"}, ZH)
    assert ref.value == pytest.approx(expected)
    assert ref.fallback_level == "canton" and ref.unit == "fraction"
    assert ref.keys_dict()["gross_income_chf_year"] == f"{x:g}"


def test_interpolation_falls_back_in_geography():
    ref = interpolate(*TAX, 60000, {"household": "single"}, GeoKey("canton", "VD"))
    assert ref.value == pytest.approx(0.04 + (0.18 - 0.04) * 0.5) and ref.fallback_level == "country"
    ref = interpolate(*TAX, 60000, {"household": "single"}, city("zurich"))
    assert ref.fallback_level == "canton"


def test_interpolation_warns_on_geography_fallback_and_uses_one_period_for_the_grid(reference_copy):
    ref = interpolate(*TAX, 60000, {"household": "single"}, GeoKey("canton", "VD"))
    assert codes(ref) == ["REFERENCE_FALLBACK"]
    # add an older and a newer grid for ZH: the grid of a single period is used, never a mix
    path = reference_copy / "tables" / "income_tax.csv"
    text = path.read_text(encoding="utf-8")
    extra = "".join(f"canton,ZH,single,{x},effective_tax_rate,rate,{v},fraction,{p},fixture_src,official,\n"
                    for p, pts in (("2024", [(20000, 0.06), (80000, 0.16)]), ("2022", [(20000, 0.01), (80000, 0.02)]))
                    for x, v in pts)
    path.write_text(text + extra, encoding="utf-8")
    from fintwin.reference import catalog
    catalog.clear_caches()
    assert interpolate(*TAX, 50000, {"household": "single"}, ZH).value == pytest.approx(0.11)       # 2024 grid
    assert interpolate(*TAX, 50000, {"household": "single"}, ZH, period="2023").value == pytest.approx(0.1125)
    old = interpolate(*TAX, 50000, {"household": "single"}, ZH, period="2022")
    assert old.value == pytest.approx(0.015) and old.period == "2022"
    early = interpolate(*TAX, 50000, {"household": "single"}, ZH, period="2015")
    assert early.period == "2022" and codes(early) == ["REFERENCE_FALLBACK"] and early.keys_dict()["period"] == "2022"


def test_interpolation_missing_grid_raises():
    with pytest.raises(ReferenceMissing):
        interpolate(*TAX, 60000, {"household": "married_2_children"}, ZH)
    with pytest.raises(ValueError):
        interpolate("income_tax", "effective_tax_rate", "no_such_column", 1.0, {}, ZH)


# ---- uprating (plan 02 §6.2) ----------------------------------------------------------------

def _rent_2022():
    return lookup("rents", RENT, "median", {"rooms": "2"}, city("zurich"), period="2022")  # period 2021


def test_value_at_none_index_leaves_value_unchanged():
    ref = _rent_2022()
    assert value_at(ref, "2030-01", None) is ref


def test_value_at_cpi_compounds_monthly_with_yearly_rates():
    ref = lookup("health_insurance", "premium_monthly", "mean",
                 {"canton": "ZH", "premium_region": "1", "age_group": "adult_26_plus",
                  "deductible_chf": "300", "insurance_model": "all"})  # period 2023, placed in 2023-07
    up = value_at(ref, "2024-07", "cpi")  # Aug 2023 .. Jul 2024: 5 months at 2023 rate, 7 at 2024
    expected = (1.021 ** (5 / 12)) * (1.011 ** (7 / 12))
    assert up.uprating_factor == pytest.approx(expected)
    assert up.value == pytest.approx(440 * expected)
    assert up.period == ref.period and up.source_id == ref.source_id


def test_value_at_wage_uses_wage_series():
    ref = lookup("salaries_graduates", "gross_annual_salary_fte", "median",
                 {"degree_level": "master_uni", "field_id": "business_economics", "years_after": "1"})
    up = value_at(ref, "2024-07", "wage")  # 2023 -> 2024: 5 months at 0.017, 7 at 0.010
    assert up.uprating_factor == pytest.approx((1.017 ** (5 / 12)) * (1.010 ** (7 / 12)))


def test_value_at_beyond_history_uses_long_run_mean_growth():
    ref = lookup("macro", "annual_rate", "value", {"series": "cpi_inflation"}, period="2024")
    hist = lookup("health_insurance", "premium_monthly", "mean",
                  {"canton": "VD", "premium_region": "all", "age_group": "adult_26_plus",
                   "deductible_chf": "300", "insurance_model": "all"})  # 2023
    up = value_at(hist, "2026-07", "cpi")  # Aug23..Dec23 (0.021), 2024 (0.011), 2025+Jan-Jul 2026 long run (0.012)
    expected = (1.021 ** (5 / 12)) * 1.011 * (1.012 ** (19 / 12))
    assert up.uprating_factor == pytest.approx(expected)
    assert ref.value == 0.011


def test_value_at_backwards_and_idempotent():
    ref = lookup("health_insurance", "premium_monthly", "mean",
                 {"canton": "ZH", "premium_region": "1", "age_group": "adult_26_plus",
                  "deductible_chf": "300", "insurance_model": "all"})
    fwd = value_at(ref, "2024-07", "cpi")
    again = value_at(fwd, "2024-07", "cpi")
    assert again.value == pytest.approx(fwd.value) and again.uprating_factor == pytest.approx(fwd.uprating_factor)
    back = value_at(fwd, "2023-07", "cpi")
    assert back.value == pytest.approx(ref.value) and back.uprating_factor == pytest.approx(1.0)
    earlier = value_at(ref, "2022-07", "cpi")
    assert earlier.uprating_factor == pytest.approx(1 / (1.028 ** (5 / 12) * 1.021 ** (7 / 12)))


def test_value_at_without_macro_rows_warns_and_leaves_value():
    ref = lookup("macro", "annual_rate", "mean", {"series": "cpi_inflation"}, period="long_run")
    out = value_at(ref, "2025-01", "cpi")  # long_run has no calendar position: cannot be uprated
    assert out.value == ref.value and out.uprating_factor == 1.0
    assert codes(out) == ["REFERENCE_MISSING"]


def test_value_at_missing_macro_table_does_not_crash(reference_copy):
    (reference_copy / "tables" / "macro.csv").unlink()
    from fintwin.reference import catalog
    catalog.clear_caches()
    ref = lookup("rents", RENT, "median", {"rooms": "2"}, city("winterthur"))
    out = value_at(ref, "2025-01", "cpi")
    assert out.value == ref.value and out.uprating_factor == 1.0
    assert codes(out) == ["REFERENCE_FALLBACK", "REFERENCE_MISSING"]   # earlier warnings are kept


def test_value_at_validates_arguments():
    ref = _rent_2022()
    with pytest.raises(ValueError):
        value_at(ref, "2025", "cpi")
    with pytest.raises(ValueError):
        value_at(ref, "2025-01", "gdp")


# ---- catalogue: cities and citations --------------------------------------------------------

@pytest.mark.parametrize("text", ["zurich", "ZURICH", "Zürich", "  zürich ", "Zurich"])
def test_resolve_city_case_and_diacritics_insensitive(text):
    assert resolve_city(text) == city("zurich")


@pytest.mark.parametrize("text", ["St Gallen", "st. gallen", "St.Gallen", "Saint-Gall", "st_gallen"])
def test_resolve_city_aliases(text):
    assert resolve_city(text) == city("st_gallen")


def test_resolve_city_unknown_municipality():
    assert resolve_city("Köniz", canton="be") == GeoKey("canton", "BE")
    with pytest.raises(ReferenceMissing):
        resolve_city("Köniz")


def test_catalogue_ids_follow_file_order():
    assert catalogue_ids("geo")[:2] == ["zurich", "winterthur"]
    assert "unil" in catalogue_ids("institutions")


def test_citation_template():
    assert citation("fixture_src") == (
        "Test Provider — Test Dataset (TD-1) — Switzerland (CH) — 2023 — Retrieved 2026-01-15 — "
        "https://example.org/data — CC0 (test fixture)"
    )
    assert citation("placeholder").startswith("Project team — Value not yet sourced")
    with pytest.raises(ReferenceMissing):
        citation("no_such_source")


def test_ref_values_are_immutable_and_hashable():
    a = lookup("rents", RENT, ["median", "mean"], {"rooms": "2"}, city("winterthur"))
    b = lookup("rents", RENT, ["median", "mean"], {"rooms": "2"}, city("winterthur"))
    assert a == b and hash(a) == hash(b) and len({a, b}) == 1
    with pytest.raises(AttributeError):
        a.value = 1.0  # type: ignore[misc]
    a.keys_dict()["rooms"] = "x"  # a copy: the value is unchanged
    assert a.keys_dict()["rooms"] == "2"


# ---- speed (plan 02 §7: 1,000 lookups < 0.5 s) ------------------------------------------------

@pytest.mark.slow
def test_thousand_lookups_on_real_data_take_less_than_half_a_second(monkeypatch):
    import time

    from fintwin.reference import catalog

    monkeypatch.delenv(catalog.ENV_REFERENCE_DIR, raising=False)
    catalog.clear_caches()
    cities = catalog.catalogue_ids("geo")
    rooms = ["room_in_shared_flat", "1", "2", "3", "4", "5_plus"]
    fields = catalog.catalogue_ids("fields_of_study")
    degrees = ["bachelor_uas", "bachelor_uni", "master_uas", "master_uni"]
    jobs = []
    for i in range(1000):  # a mix of the lookups the engine does; distinct keys, so memoisation can't help
        kind = i % 4
        if kind == 0:
            jobs.append(lambda i=i: lookup("rents", RENT, ["median", "mean"], {"rooms": rooms[i % 6]},
                                           city(cities[i % len(cities)]), period=str(2023 + i % 2)))
        elif kind == 1:
            jobs.append(lambda i=i: distribution("salaries_graduates", "gross_annual_salary_fte",
                                                 {"degree_level": degrees[i % 4], "field_id": fields[i % len(fields)],
                                                  "years_after": str(1 + 4 * (i % 2))}))
        elif kind == 2:
            jobs.append(lambda i=i: interpolate("income_tax", "effective_tax_rate", "gross_income_chf_year",
                                                20000 + 100 * i, {"household": "single"},
                                                GeoKey("canton", "ZH" if i % 2 else "VD")))
        else:
            jobs.append(lambda i=i: value_at(lookup("rents", RENT, ["median", "mean"], {"rooms": "2"},
                                                    city(cities[i % len(cities)])), f"2027-{1 + i % 12:02d}", "cpi"))
    start = time.perf_counter()
    for job in jobs:
        job()
    cold = time.perf_counter() - start
    start = time.perf_counter()
    for job in jobs:
        job()
    warm = time.perf_counter() - start
    print(f"1000 mixed lookups: cold {cold:.3f} s (incl. loading tables), warm {warm:.3f} s")
    assert cold < 0.5 and warm < 0.5
