# 02 — API reference

Base URL locally: `http://localhost:8000`. All bodies are JSON (UTF-8), except the upload, which is
`multipart/form-data`. Every error has the same body (see [07](07-errors-limits-caching.md)):

```json
{"error": {"code": "NOT_FOUND", "message": "readable text you may show", "details": {"profile_id": "P09999"}}}
```

## Overview

| # | Method | Path | Use it for | Typical time |
|---|---|---|---|---|
| 1 | GET | `/health` | Startup check, versions | < 0.1 s |
| 2 | GET | `/questionnaire` | Rendering the questionnaire | < 0.1 s |
| 3 | GET | `/catalog/events` | Rendering the "add a choice" forms | < 0.1 s |
| 4 | GET | `/catalog/options/{kind}` | Dropdown contents (cities, universities, …) | < 0.1 s |
| 5 | GET | `/profiles/dataset` | Person picker (1,200 synthetic people) | < 0.5 s |
| 6 | POST | `/profiles/dataset/{profile_id}` | Build a demo person's profile (optionally with answers) | ~0.1 s |
| 7 | POST | `/profiles/upload` | Build a profile from the user's own transactions + answers | ~0.1–1 s |
| 8 | GET | `/profiles/{profile_id}` | Re-read a built profile | < 0.1 s |
| 9 | POST | `/scenarios/run` | Simulate the decision tree | ~1–4 s (10 years), ~6–15 s (30 years) depending on the machine; cached repeats ~0.01 s |
| 10 | GET | `/sources/{source_id}` | Full details of a cited source | < 0.1 s |

Steps 6 and 7 **store** the profile on the server under its `profile_id`. Step 9 needs a stored profile:
call 6 or 7 first, otherwise you get `404 NOT_FOUND` ("build it first").

---

## 1. `GET /health`

```json
{"status": "ok", "engine_version": "0.1.0", "contracts_version": "1.0.0", "reference_data_hash": "a0d725…"}
```

`contracts_version` is the version of the request-side contracts (questionnaire, answers, request,
profile). The scenario result carries its own `schema_version` (currently `1.2.0`).
`reference_data_hash` here is the full SHA-256 (64 hex characters); the scenario result has a **different,
shorter** `reference_data_hash` (16 hex characters, computed over a different set of files). Don't compare
the two; show the one from the result in an "about this calculation" footer.

## 2. `GET /questionnaire`

Returns [`contracts/questionnaire.json`](../questionnaire.json) unchanged: 4 sections (`about`, `money`,
`goals`, `habits`) with 25 questions. How to render it, and which questions to show first:
[03-profile-and-questionnaire.md](03-profile-and-questionnaire.md).

## 3. `GET /catalog/events`

Returns [`contracts/event-catalog.json`](../event-catalog.json), without the choice types of phases that
are not enabled yet. Enabled today (phases 1 and 2): `start_studies`, `start_job`, `move`, `one_off`,
`recurring_change`, `change_workload`, `career_break`, `invest_monthly`, `buy_home`. Phase 3 (`have_child`,
`scholarship`) is hidden until it is built; it will then appear here without any frontend change. Every field of
every choice: [04-scenarios-and-choices.md](04-scenarios-and-choices.md).

## 4. `GET /catalog/options/{kind}`

Dropdown values. Each option is `{value, label, group?, extra?}`: send `value`, show `label`; `group` can
be used for `<optgroup>`.

| `kind` | Count | Example option | Used by |
|---|---|---|---|
| `cantons` | 26 | `{"value":"ZH","label":"Zurich","extra":{"great_region":"CH04"}}` | question `about.canton` |
| `cities` | 15 | `{"value":"zurich","label":"Zurich","group":"ZH","extra":{"canton":"ZH"}}` | `about.city`, `move.city_id`, `start_job.city_id`, `buy_home.city_id` |
| `institutions` | 19 | `{"value":"eth_zurich","label":"ETH Zurich","group":"federal_institute","extra":{"city_id":"zurich"}}` | `start_studies.institution_id` |
| `fields_of_study` | 15 | `{"value":"business_economics","label":"Business and economics","extra":{"fso_field_code":"UH2"}}` | `start_studies.field_id`, `about.education_field` |
| `occupations` | 30 | `{"value":"software_developer","label":"Software developer","extra":{"typical_education":"tertiary_uas"}}` | `start_job.occupation_id`, `about.occupation_id` |
| `countries` | 9 | `{"value":"DE","label":"Germany","extra":{"currency":"EUR"}}` | phase 2: moving abroad (not enabled yet) |
| `profile_categories` | depends on the person | `{"value":"rent","label":"Rent","group":"context_cost"}` | `recurring_change.target`; **needs `?profile_id=`** |

Load them once per session and cache them in the frontend; they only change when reference data changes.
An unknown kind returns `404` with `details.known` listing the valid kinds.

## 5. `GET /profiles/dataset`

The demo people (synthetic data shipped with the challenge), for a person picker:

```json
[
  {"profile_id": "P00001", "display_name": "Alexia", "age": 20, "employment_status": "student", "city": "Lausanne"},
  {"profile_id": "P00002", "display_name": "Rafael", "age": 70, "employment_status": "retired", "city": "Geneva"}
]
```

1,200 entries (~125 KB). `city` is a display name ("St Gallen", "Neuchatel") that does not match the
labels of `GET /catalog/options/cities` exactly; filter by these strings, and use `context.city_id` of a
built profile when you need the id. `employment_status` ∈ `employed`, `part_time`, `self_employed`, `student`,
`unemployed`, `retired`. `age` here is the age at the start of the data; the profile has the current age.
Offer filters by status, age and city, and a few suggested personas (see
[03](03-profile-and-questionnaire.md#suggested-demo-personas)).

## 6. `POST /profiles/dataset/{profile_id}`

Builds the profile of a demo person from their 24 months of transactions and stores it.

- Body: **empty**, or `QuestionnaireAnswers` ([schema](../questionnaire-answers.schema.json)) to
  override what the data says, e.g. a different home or goals:

  ```json
  {"schema_version": "1.0.0",
   "answers": {"about.housing_rooms": "2", "habits.risk_tolerance": "high",
               "goals.list": [{"name": "Trip", "type": "travel", "target_chf": 3000,
                               "target_month": "2028-06", "priority": "medium"}]}}
  ```

  Only the answers you send change; everything else comes from the data or the questionnaire defaults.
- Response: `Profile` ([schema](../profile.schema.json), [example](../examples/profile.example.json)).
  What to show from it: [03](03-profile-and-questionnaire.md#what-to-show-from-the-profile).
- Calling it again **rebuilds** the profile (same `profile_id`). Do that whenever the answers change, then
  rerun the scenarios: cached results of the old profile are not reused, because the cache key includes
  the profile's content.
- Errors: `404 NOT_FOUND` (unknown id); `422 PROFILE_INPUT_ERROR` with a readable message, e.g.
  `answer 'about.housing_rooms' must be one of room_in_shared_flat, 1, 2, 3, 4, 5_plus; got '7'`.

## 7. `POST /profiles/upload`

Builds a profile from the user's own transactions. `multipart/form-data` with these fields:

| Field | Required | Content |
|---|---|---|
| `transactions` | yes | A file: CSV or JSON array of rows (≤ 20 MB). Format: [03](03-profile-and-questionnaire.md#upload-format) |
| `answers` | yes | A `QuestionnaireAnswers` JSON object (as a file or a text field). Must contain at least `about.age`, `about.canton`, `about.employment_status` and `money.cash_today_chf` |
| `as_of_date` | no | `YYYY-MM-DD`: the "today" of the profile. Default: date of the latest transaction |

```ts
const form = new FormData();
form.append("transactions", file);                       // File from <input type="file">
form.append("answers", JSON.stringify({ schema_version: "1.0.0", answers }));
const profile = await api<any>("/profiles/upload", { method: "POST", body: form });  // no Content-Type header: the browser sets it
```

- Response: `Profile` with `profile_id` = `"U-" + 8 hex characters`. The id is derived from the file and
  the answers, so the same upload gives the same id.
- Errors: `422 PROFILE_INPUT_ERROR`, e.g.
  `required answer(s) missing for an uploaded ledger: about.age, about.canton, about.employment_status`;
  `413` if a part is too large; `400 BAD_JSON` if `answers` is not JSON.

## 8. `GET /profiles/{profile_id}`

Returns the stored profile (same body as 6 and 7). `404` if it was never built. Profiles survive server
restarts.

## 9. `POST /scenarios/run`

Body: `ScenarioRequest` ([schema](../scenario-request.schema.json),
[example](../examples/scenario-request.example.json)). How to build it:
[04-scenarios-and-choices.md](04-scenarios-and-choices.md).

```json
{
  "schema_version": "1.0.0",
  "profile_id": "P00001",
  "horizon_months": 120,
  "options": {"output_resolution": "year"},
  "tree": {
    "id": "root", "label": "Today", "events": [],
    "children": [
      {"id": "work_now", "label": "Start working now", "children": [],
       "events": [{"id": "job_now", "template": "start_job", "label": "Commercial employee in Lausanne",
                   "start_month_offset": 0,
                   "params": {"occupation_id": "commercial_employee", "city_id": "lausanne"}}]}
    ]
  }
}
```

`schema_version` of a request is `"1.1.0"` (requests with `"1.0.0"` are still accepted and behave as before).

Request `options` (all optional):

| Option | Default | Effect |
|---|---|---|
| `output_resolution` | `"month"` | `"year"`: one point per year in `series` (summaries are always computed on monthly data) |
| `quantiles` | `[5,25,50,75,95]` | which quantiles `series` and the summaries contain (1 to 9 integers, 1 to 99) |
| `include_expected_path`, `include_uncertainty_breakdown`, `include_value_of_information` | `true` | switch the heavy parts off for a fast first answer |
| `compare_to` (1.1.0) | none | id of a branch of **this request** (`"baseline"` or the node ids joined by `/`, e.g. `"root/work_now"`). Every other branch is then also compared with it: `summary.delta_vs_reference`, `text.comparison_reference`, `summary.break_even.against` and the reference of `text.conflict_lines`. An unknown id gives `422 INVALID_REQUEST` with `details.param = "options.compare_to"` |
| `balances` (1.1.0) | all five | subset of `["cash","investments","debt","net_worth","liquid"]`. `series` then holds `months` plus only these keys (smaller answer for a chart that needs one balance). Summaries are unchanged |

Response: `ScenarioResult` ([schema](../scenario-result.schema.json),
[example](../examples/scenario-result.example.json)): one block per branch plus a **baseline**
("Nothing changes") that the backend always adds. Every field:
[05-reading-the-result.md](05-reading-the-result.md).

Response headers: `X-Cache: hit|miss`, and `X-Cache-Key`. Both are exposed to the browser through CORS.

Measured times for the example request (4 branches, 60 months, 2,000 paths; a second machine measured about 3×
faster, so treat these as upper values):

| Options | Time | Size |
|---|---|---|
| default (`year`, with breakdown and value of information) | ~3–4 s | ~240 KB |
| `include_uncertainty_breakdown: false`, `include_value_of_information: false` | ~1 s | ~240 KB |
| `output_resolution: "month"` | ~3 s | ~320 KB |
| `horizon_months: 360` (30 years) | ~14 s | ~760 KB |
| identical request again | ~0.01 s | same |

**Tip:** for a fast first answer, run once without breakdown and value of information, show it, then
run again with both and fill in the "what drives the uncertainty" panel when it arrives.

Errors: `404` unknown profile; `422 INVALID_REQUEST`, `INVALID_PARAMS`, `UNKNOWN_TEMPLATE`,
`TOO_MANY_BRANCHES` with `details.node_id`, `details.event_id`, `details.param`, which you can use to
highlight the faulty form field. Examples are in [07](07-errors-limits-caching.md#examples).

## 10. `GET /sources/{source_id}`

Full record of a source cited in a result (`result.sources[]` already contains `citation`, `url`,
`quality` and `license`; call this only for a details view):

```json
{"source_id": "fso_rents_by_rooms_cities_2022_2024",
 "provider": "Swiss Federal Statistical Office (FSO/BFS)",
 "dataset_title": "Average rent in francs by number of rooms for the 10 largest cities, 2022-2024 pooled",
 "dataset_code": "je-d-09.03.03.42_2022-2024",
 "url": "https://www.bfs.admin.ch/asset/de/je-d-09.03.03.42_2022-2024",
 "geography": "10 largest Swiss cities", "reference_period": "2022-2024 (pooled)", "retrieved": "2026-12-03",
 "license": "FSO terms of use OPEN-BY: open use, source must be provided",
 "attribution": "Source: FSO – SE, GWS", "notes": "…", "citation": "Swiss Federal Statistical Office (FSO/BFS) — …"}
```
