# 02 — Reference data: tables, sources, fallbacks

Read `00-overview.md` first. Data lives in `reference-data/`; the code that reads it lives in
`modelling/src/fintwin/reference/`. Table list with status: `reference-data/catalog.csv`.

## 1. Purpose

Facts about the world that the twin needs to model choices a user has **not** made yet (salary after a
degree, rent in another city, health insurance in another canton, tax, tuition, rates, labour market,
rules). Every value has a source that the user can see. The tables cover the realistic choice space of
young people in Switzerland (and later a few countries abroad) so the app is not tied to one persona.

## 2. Principles

1. **Official first.** Prefer FSO/BFS, SNB, FOPH/BAG, ESTV/FTA, SECO, BSV, Eurostat, OECD and institutions'
   own pages. Private sources only when no official one exists, with `quality = estimate`.
2. **Never invent a value.** If a value cannot be found, leave the row out; the fallback (§6) supplies a
   coarser value and the result shows which level was used. Placeholders are allowed only as explicit
   rows with `quality = placeholder` and `source_id = placeholder`, and every result lists them.
3. **One format for every table** (§3), so one loader and one validator serve all tables.
4. **Reproducible.** Downloaded data is transformed by a script; manually entered data records where each
   number was read (table/page) in `notes`.
5. **Licences respected.** Record the licence of each source; if redistribution of the raw file is unclear,
   do not commit the raw file (only the derived table and the URL). See
   `resources/data-usage-and-licenses.md`.

## 3. Common table format

Every file `reference-data/tables/<table_id>.csv` has **table-specific key columns** (listed in §5)
followed by these **standard columns**, in this order:

| Column | Type | Meaning |
|---|---|---|
| `metric` | string | what is measured, e.g. `gross_annual_salary_fte` |
| `stat` | enum | `value`, `mean`, `median`, `p10`, `p25`, `p75`, `p90`, `sd`, `rate` ; convention: rates and shares use `rate` (some tables), single facts `value`; callers of single-valued metrics pass the preference `["value", "rate"]` |
| `value` | number | finite number |
| `unit` | enum | `CHF/month`, `CHF/year`, `CHF/semester`, `CHF/hour`, `CHF`, `years`, `fraction`, `fraction/year`, `fraction/month`, `months`, `semesters`, `index`, `count` |
| `period` | string | reference period of the value: `YYYY`, `YYYY-MM` or `long_run` |
| `source_id` | string | row in `reference-data/sources.csv` |
| `quality` | enum | `official` (copied from an official source), `official_derived` (computed from official data by a documented script), `estimate` (non-official or own estimate, documented), `placeholder` |
| `notes` | string | where exactly the number comes from (table id, page, cell), derivation, caveats |

Rules: no duplicate `(keys…, metric, stat, period)`; `value` never empty; wildcard key value `all` means
"any value of this key" and is only used when the source does not split by that key.

**Geography keys** use two columns `geo_level` (`city`, `canton`, `region`, `country`) and `geo_code`
(city id from `geo.csv`, canton code like `VD`, FSO great-region code, ISO country code like `CH`).

### 3.1 `sources.csv`

One row per source, columns:
`source_id, provider, dataset_title, dataset_code, url, geography, reference_period, retrieved, license, attribution, notes`

- `source_id`: lowercase slug `<provider>_<dataset>_<period>`, e.g. `fso_rents_by_rooms_2023`.
- `retrieved`: `YYYY-MM-DD`.
- Citation shown to users (template from `resources/data-usage-and-licenses.md`):
  `Provider — Dataset title/code — Geography — Reference period — Retrieved YYYY-MM-DD — URL — License`.
- A row `placeholder` exists with provider `Project team` and notes "value not yet sourced". It is exempt
  from the `url`, `retrieved` and `license` checks (§9).

### 3.2 `catalog.csv`

One row per planned table: `table_id, file, priority, key_columns, metrics, status, notes`.
`status` ∈ `planned`, `in_progress`, `done`. Update it whenever a table changes.

## 4. Catalogue tables (lists of things a user can choose)

These have no standard columns except `source_id` and `notes`; they define the ids used everywhere.

| File | Columns | Content |
|---|---|---|
| `cantons.csv` | `canton, name_en, great_region, language, source_id, notes` | all 26 cantons; `great_region` = FSO NUTS-2 code (`CH01` Lake Geneva … `CH07` Ticino) |
| `geo.csv` | `city_id, name, aliases, canton, great_region, premium_region, country, source_id, notes` | cities in §4.1; `aliases` = `;`-separated spellings (e.g. `St Gallen;St. Gallen`), used to match `Data/` and user input |
| `fields_of_study.csv` | `field_id, label_en, fso_field_code, fso_field_label, source_id, notes` | §4.2 |
| `occupations.csv` | `occupation_id, label_en, isco08_code, typical_education, source_id, notes` | §4.3 |
| `institutions.csv` | `institution_id, name, type, city_id, url, source_id, notes` | §4.4; `type` ∈ `university`, `federal_institute`, `uas`, `teacher_education` |
| `countries.csv` (P2) | `country, name_en, currency, source_id, notes` | §4.5 |

### 4.1 Cities (MVP, 15)

`zurich, geneva, basel, lausanne, bern, winterthur, lucerne, st_gallen, lugano, biel_bienne, fribourg,
neuchatel, zug, chur, sion`. This covers every city in `Data/synthetic-profiles.csv` (Basel, Bern, Biel,
Fribourg, Geneva, Lausanne, Lucerne, Lugano, Neuchatel, St Gallen, Winterthur, Zurich) through aliases.
Any other municipality maps to its canton (fallback §6).

### 4.2 Fields of study (MVP, 15)

`business_economics, law, medicine_pharmacy, health_nursing, engineering, computer_science,
natural_sciences, mathematics_statistics, architecture_construction, humanities, social_sciences,
education_teaching, arts_design_music, agriculture_environment, interdisciplinary_other`.
Map each to the field classification used by the FSO graduate survey; if one FSO field covers several of
ours, repeat its code and say so in `notes`.

### 4.3 Occupations (MVP, 30)

`software_developer, data_analyst, mechanical_engineer, civil_engineer, electrician, polymechanic,
carpenter, commercial_employee, accountant, bank_relationship_manager, marketing_specialist,
project_manager, administrative_assistant, customer_service_agent, retail_sales_assistant, cook,
hospitality_staff, logistics_worker, nurse, physician_resident, pharmacy_assistant, social_worker,
childcare_worker, primary_teacher, secondary_teacher, police_officer, laboratory_technician, architect,
graphic_designer, lawyer_junior`. Each gets its ISCO-08 code (4-digit where possible) so it can be joined to
FSO earnings tables.

### 4.4 Institutions (MVP, 19)

Ids (use exactly these): `eth_zurich`, `epfl`, `uzh` (Zurich), `unige` (Geneva), `unil` (Lausanne),
`unibe` (Bern), `unibas` (Basel), `unifr` (Fribourg), `unine` (Neuchâtel), `unilu` (Lucerne), `unisg`
(St. Gallen, HSG), `usi` (Università della Svizzera italiana); universities of applied sciences `zhaw`,
`hes_so`, `fhnw`, `bfh`, `hslu`, `supsi`, `ost`. Multi-site institutions use their main city in
`city_id` and list other sites in `notes`.

### 4.5 Countries (P2, 9)

`DE, FR, IT, AT, ES, NL, SE, GB, US`.

## 5. Value tables

Priority P1 = needed for milestone M3/M4; P2 = needed for phase-2 templates; P3 = later.
"Candidate sources" are starting points to verify, not facts.

### 5.1 `salaries_graduates.csv` — P1
- Keys: `degree_level` (`bachelor_uas`, `bachelor_uni`, `master_uas`, `master_uni`, `phd`), `field_id`
  (or `all`), `years_after` (`1`, `5`).
- Metrics: `gross_annual_salary_fte` (CHF/year; stats `p25`, `median`, `p75`), `unemployment_rate_ilo`
  (fraction), `share_employed_in_field` (fraction, optional).
- Candidate sources: FSO graduate survey (survey of higher-education graduates, 1 and 5 years after
  graduation), published tables by field and degree.
- Used by: `start_job` with `occupation = graduate` (plan 03 §4.2).

### 5.2 `salaries_occupations.csv` — P1
- Keys: `occupation_id`, `geo_level`/`geo_code` (`region` great region or `country CH`), `age_band`
  (`18-25`, `26-35`, `36-50`, `51-65`, or `all`).
- Metrics: `gross_monthly_salary_fte` (CHF/month; `p25`, `median`, `p75`; record in `notes` whether the
  source includes the 13th salary pro rata), `apprentice_monthly_wage` (CHF/month, key `age_band = all`,
  optional, P2).
- Candidate sources: FSO Swiss Earnings Structure Survey (LSE) tables by ISCO group, region and age;
  FSO salary calculator (Salarium) for cross-checks.

### 5.3 `social_contributions.csv` — P1
- Keys: `contribution` (`ahv_iv_eo`, `alv`, `bvg_savings`, `nbu`), `age_band`
  (`all` or BVG age bands `18-24` (rate 0), `25-34`, `35-44`, `45-54`, `55-65`). The ALV solidarity
  contribution was abolished on 2023-01-01 and is not modelled.
- Metrics: `employee_rate` (fraction of gross), `ceiling_chf_year`, `entry_threshold_chf_year`,
  `coordination_deduction_chf_year`, `bvg_upper_limit_chf_year` (maximum insured salary),
  `bvg_min_coordinated_salary_chf_year` (CHF/year).
- Candidate sources: AHV/IV information sheets, SECO (unemployment insurance), BSV (BVG minimums).
  BVG: legal minimum age credits; employee share = half (record as `official_derived` with the
  assumption in `notes`). NBU: typical rate, `estimate`.

### 5.4 `income_tax.csv` — P1
- Keys: `geo_level`/`geo_code` = `canton`/canton code (the source's figures are for the cantonal capital;
  name the capital in `notes`; fallback `country`), `household`
  (`single`, `married_no_children`, `married_2_children`), `gross_income_chf_year` (grid, e.g. 20,000 …
  200,000).
- Metric: `effective_tax_rate` (fraction of gross income; federal + cantonal + communal (+ church if the
  source includes it, say so in `notes`)).
- Candidate sources: ESTV/FTA statistics "tax burden in the cantonal capitals" by gross wage income.
- Lookup: linear interpolation over the income grid; below the first grid point interpolate to 0 at 0;
  above the last point use the last rate. Withholding tax for foreign residents: out of scope.

### 5.5 `rents.csv` — P1
- Keys: `geo_level`/`geo_code` (city if available, canton, CH), `rooms` (`room_in_shared_flat`, `1`, `2`,
  `3`, `4`, `5_plus`).
- Metrics: `net_rent_monthly` (CHF/month; `stat` exactly as published, `mean` or `median`,
  never relabelled; lookups prefer `median`, then `mean`, §6), `asking_rent_monthly` (new leases; optional).
- Candidate sources: FSO structural survey — average rent by number of rooms and canton; cantonal/city
  statistical offices for cities; student housing foundations for `room_in_shared_flat` (`estimate`).
- Notes: existing-lease averages are lower than rents for a new lease. Until `asking_rent_monthly` exists,
  the rule `new_lease_premium` (rules table) is applied after a move and shown in the trace.

### 5.6 `health_insurance.csv` — P1
- Keys: `canton`, `premium_region` (`0`-`3` or `all`), `age_group` (`child_0_18`, `young_adult_19_25`,
  `adult_26_plus`), `deductible_chf` (`0`, `300`, `2500`), `insurance_model` (`standard` or `all`).
- Metric: `premium_monthly` (CHF/month; `mean`).
- Candidate sources: FOPH/BAG premium statistics (average premiums by canton and age group), priminfo.
- Default deductible when the user gave none: `modelling/config/profile_defaults.json` (adults and young
  adults 300, children 0), listed as an assumption. Premiums are looked up again when a household member
  changes age group (e.g. turns 26).

### 5.7 `tuition.csv` — P1
- Keys: `institution_id`, `level` (`bachelor`, `master`, `phd`), `student_origin` (`resident`, `foreign`).
- Metrics: `fee_per_semester` (CHF/semester), `typical_duration` (semesters), `study_material_monthly`
  (CHF/month, `estimate`, optional).
- Sources: each institution's official fee page (one `sources.csv` row per institution).

### 5.8 `macro.csv` — P1
- Keys: `series` (`cpi_inflation`, `nominal_wage_growth`, `snb_policy_rate`, `mortgage_reference_rate`,
  `savings_deposit_rate`, `portfolio_return_low`, `portfolio_return_medium`, `portfolio_return_high`).
- Rows: yearly history (`period = YYYY`, `stat = value`) and projection rows (`period = long_run`,
  `stat = mean` and `sd`, `quality = official_derived` with the history window in `notes`).
- Candidate sources: FSO CPI, FSO wage index, SNB data portal; portfolio returns from a documented long
  index series (licence!), otherwise `estimate`.
- Units: `fraction/year`.

### 5.9 `labour_market.csv` — P1
- Keys: `geo_level`/`geo_code` (canton or CH), `age_band` (`15-24`, `25-49`, `50-64`, `all`).
- Metrics: `unemployment_rate` (fraction), `monthly_job_loss_hazard` (fraction/month, `official_derived`:
  monthly inflows into unemployment ÷ employed persons; derivation in `notes`),
  `mean_unemployment_duration` (months).
- Candidate sources: SECO labour-market statistics (amstat), FSO labour force survey.

### 5.10 `rules.csv` — P1 (grows with templates)
- Keys: `rule_id`, `scope` (`CH` or a canton code).
- One row per parameter; `metric = value`. Initial rule ids:
  - Unemployment insurance: `alv_replacement_rate_standard`, `alv_replacement_rate_reduced_conditions`
    (text in notes), `alv_replacement_rate_with_dependants`, `alv_low_income_threshold_monthly` (insured
    monthly earnings up to which the 80 % rate applies, AVIG Art. 22 para. 2), `alv_min_contribution_months`,
    `alv_framework_period_months`, `alv_max_benefit_months_under_25`, `alv_max_benefit_months_short`
    (260 allowances), `alv_contribution_months_standard` (18), `alv_max_benefit_months_standard`,
    `alv_waiting_days`.
  - Finance: `overdraft_interest_annual` (consumer-credit ceiling), `pillar3a_max_employed`.
  - Housing: `new_lease_premium` (`estimate`), `rent_ancillary_share` (`estimate`),
    `moving_cost_domestic`, `moving_cost_abroad` (`estimate`).
  - Home purchase (P2): `mortgage_imputed_rate`, `mortgage_max_cost_to_income`,
    `mortgage_min_equity_share`, `mortgage_min_hard_equity_share`, `mortgage_amortise_to_share`,
    `mortgage_amortise_years`, `home_maintenance_rate`.
  - Minimum wages: `minimum_wage_hourly` with `scope` = cantons that have one.
- Candidate sources: AVIG/LACI and arbeit.swiss, consumer credit ordinance, Swiss bank affordability
  guidelines (self-regulation documents), cantonal minimum-wage laws.

### 5.11 P2 tables

| Table | Keys | Metrics | Candidate sources |
|---|---|---|---|
| `transport.csv` | geo, `product` (`local_monthly`, `ga_youth_annual`, `ga_adult_annual`, `half_fare_annual`) | `price` (CHF/month or CHF/year) | SBB, regional fare networks |
| `spending_elasticities.csv` | `model_category` | `income_elasticity` (fraction) | derived from FSO Household Budget Survey (HABE) spending by income class; derivation script required |
| `abroad.csv` | `country` | `price_level_index` (index, CH comparable), `net_earnings_monthly` (stat `mean`: OECD average worker; no median source covers all countries), `tax_wedge_average`, `health_insurance_monthly` (only where health is a separate premium, e.g. NL, US; elsewhere it is part of social contributions in the tax wedge and has no row), `fx_chf_per_unit` | Eurostat (price levels, earnings), OECD Taxing Wages, SNB exchange rates |
| `mortgage_rates.csv` | `product` (`saron`, `fixed_5y`, `fixed_10y`) | `rate` (fraction/year, monthly periods) | SNB data portal |
| `property_prices.csv` | geo, `property_type` (`apartment`, `house`) | `price_per_m2` (CHF) | cantonal statistics, FSO residential property price index (index only; levels need another source) |

### 5.12 P3 tables

| Table | Keys | Metrics | Candidate sources |
|---|---|---|---|
| `family.csv` | `canton`, `child_age_band` | `child_allowance_monthly`, `childcare_daily_cost`, `child_direct_cost_monthly` | BSV family allowances; cantonal childcare tariffs (`estimate`); FSO child-cost studies |
| `student_support.csv` | `canton` | `scholarship_mean_annual`, `share_receiving` | FSO scholarship statistics; cantonal offices |

## 6. Fallbacks and lookups

Lookup order for geography: `city → canton → region → country (CH)`. For other keys: exact value, then
`all`. For `period`: the latest period ≤ the requested one (default: latest available); if none exists, the
earliest later period, flagged in `RefValue.resolved_keys["period"]` and warned as `REFERENCE_FALLBACK`.
Every resolved value carries `fallback_level` (`exact`, `city`, `canton`, `region`, `country`, `wildcard`:
the contract enum), shown in traces and counted in warnings (`REFERENCE_FALLBACK`). Tables without
geography resolve as `exact` (or `wildcard` when a key fell back to `all`). `stat` may be an ordered
preference list, e.g. `["median", "mean"]`: geography first, i.e. at each fallback level the statistics
are tried in order; `RefValue.stat` records the one used. If nothing resolves: `ReferenceMissing` is raised and
the caller decides (plan 01 §6, plan 03 §7).

### 6.1 Distributions from quantiles

Salaries are uncertain for a user who has no offer yet. The loader turns quantiles into a log-normal:

- `μ = ln(median)`
- `σ = (ln p75 − ln p25) / 1.349`; if only `p10`/`p90`: `σ = (ln p90 − ln p10) / 2.563`
- if only a median exists: `σ = default_log_sd` from `modelling/config/reference_defaults.json`
  (default 0.20), and the trace shows "spread not sourced".

### 6.2 Uprating to the simulation date

Values describe their `period`. `value_at(ref, target_month, index)` scales a value to `target_month` with
the `macro.csv` yearly history: `cpi` for prices, rents, premiums and tuition; `wage` for salaries; `None`
for rates and rules. Beyond the last history year the long-run mean growth is used. Missing macro rows →
value unscaled + warning `REFERENCE_MISSING`. The factor is stored in `RefValue.uprating_factor` so
traces can show it. Profiles uprate to `as_of_month` (plan 01 §6), the engine to `start_month` (plan 03
§7.3); from there the path's own indices apply.

## 7. Code: `modelling/src/fintwin/reference/`

```
reference/
├── catalog.py     loads catalog.csv, sources.csv, catalogue tables (cities, fields, occupations…)
├── tables.py      loads value tables into pandas, typed + validated (§3)
├── lookup.py      lookup(), distribution(), interpolate() with fallbacks (§6)
├── citation.py    citation string for a source_id (§3.1)
└── validate.py    validator CLI (§9)
```

API (all functions pure, data cached on first load):

```python
@dataclass(frozen=True)          # immutable and hashable
class RefValue:
    value: float; unit: str; table: str; metric: str; stat: str; period: str
    source_id: str; quality: str; fallback_level: str
    resolved_keys: tuple[tuple[str, str], ...]          # sorted pairs; .keys_dict() returns a dict copy
    uprating_factor: float = 1.0
    warnings: tuple[tuple[str, str], ...] = ()          # (code, message), e.g. REFERENCE_FALLBACK

@dataclass(frozen=True)
class LogNormalRef:
    mu: float; sigma: float; refs: tuple[RefValue, ...]; quality: str; spread_sourced: bool

def lookup(table: str, metric: str, stat: str | Sequence[str], keys: dict[str, str],
           geo: GeoKey | None = None, period: str | None = None) -> RefValue
def distribution(table: str, metric: str, keys: dict[str, str], geo: GeoKey | None = None,
                 period: str | None = None) -> LogNormalRef   # quantiles from the SAME resolved row set
def interpolate(table: str, metric: str, x_key: str, x: float, keys: dict[str, str],
                geo: GeoKey | None = None, period: str | None = None) -> RefValue  # e.g. income_tax
def value_at(ref: RefValue, target_month: str, index: str | None) -> RefValue   # §6.2
def citation(source_id: str) -> str
def resolve_city(name: str, canton: str | None = None) -> GeoKey   # aliases, case/diacritics-insensitive
```

- Import from the module: `from fintwin.reference.lookup import lookup, distribution, interpolate, value_at`
  (not re-exported from the package, to avoid shadowing the module name).
- **Warnings travel with the value** (`RefValue.warnings`), never through Python's global `warnings`
  module: callers (profile, engine) collect them into their own per-run warning list, which keeps results
  deterministic and thread-safe in the API. `ReferenceMissing` is still raised when nothing resolves.
- Tables are loaded once and cached read-only (no per-call copies); resolution results may be memoised.
  Target: 1,000 lookups < 0.5 s.

## 8. Collection workflow (one table at a time)

1. Read the table's spec in §5. Set its `status` to `in_progress` in `catalog.csv`.
2. Find the official source; prefer a structured download (FSO PXWeb export, SNB data portal, CSV/XLSX).
3. Add the `sources.csv` row first (with licence and retrieval date).
4. Download to `reference-data/raw/<source_id>/` (git-ignored unless the licence clearly allows
   redistribution; then add an exception in `reference-data/.gitignore`).
5. Write `reference-data/scripts/build_<table_id>.py` that reads `raw/` and writes `tables/<table_id>.csv`
   deterministically. For values copied by hand from a web page or PDF, edit the CSV directly and put the
   page/table/cell in `notes`.
6. LLM-assisted extraction from PDFs is allowed **only** with a human check of every value against the
   source; such rows get the source's page in `notes` and `quality = official` only if the check passed.
7. Run the validator (§9); fix all errors. Set `status = done`.

## 9. Validation (`python -m fintwin.reference.validate`)

Errors (non-zero exit):
- missing standard columns, wrong order, unknown enum value, non-finite `value`;
- duplicate `(keys…, metric, stat, period)`;
- `source_id` not in `sources.csv`; `sources.csv` row missing `url`, `retrieved` or `license`
  (except the `placeholder` row);
- keys not matching `catalog.csv` `key_columns`; unknown ids (city, canton, field, occupation, institution);
- plausibility ranges violated (`reference-data/checks.csv`: `table, metric, unit, min, max`; created with
  the first table).

Coverage report (written to `reference-data/coverage-report.md`, never an error):
- every city resolves `rents` for rooms `room_in_shared_flat`, `1`, `2`, `3` and the fallback level used;
- every canton resolves `health_insurance` for all three age groups and `income_tax` for all households;
- every field resolves `salaries_graduates` for `bachelor_uas`, `bachelor_uni`, `master_uni`;
- every occupation resolves `salaries_occupations` for CH;
- number of `placeholder` and `estimate` rows per table.

Tests: `modelling/tests/test_reference_lookup.py` (fallback order, wildcard, period, distribution maths,
interpolation edges, alias matching) and `test_reference_validate.py` (each error type on a small fixture
folder `modelling/tests/fixtures/reference/`).

## 10. Open questions

1. Which FSO graduate-survey tables give quartiles (not only medians) by field? Decides whether
   salary uncertainty is sourced or uses `default_log_sd`.
2. Whether a licence-safe long-run portfolio return series exists, or returns stay `estimate`.
