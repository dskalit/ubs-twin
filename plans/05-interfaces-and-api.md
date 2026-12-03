# 05 — Interfaces and API

Read `00-overview.md` first. This plan governs `contracts/` (shared with the frontend teammate) and
`modelling/src/fintwin/api/`.

## 1. Contracts

| File | What it defines | Producer → consumer |
|---|---|---|
| `contracts/profile.schema.json` | `Profile` (plan 01 §9) | backend → frontend |
| `contracts/questionnaire.json` | the questions, sections, types, options, defaults, conditions | backend → frontend (renders it) |
| `contracts/questionnaire-answers.schema.json` | answers sent by the frontend | frontend → backend |
| `contracts/event-catalog.json` | event templates and their parameters (scenario builder forms) | backend → frontend |
| `contracts/scenario-request.schema.json` | `ScenarioRequest` with the decision tree | frontend → backend |
| `contracts/scenario-result.schema.json` | `ScenarioResult` | backend → frontend |
| `contracts/error.schema.json` | error body of every non-2xx response | backend → frontend |
| `contracts/examples/*.json` | one valid example per schema (Alexia-like, numbers illustrative) | both |

JSON Schema draft 2020-12. Objects are strict (`additionalProperties: false`) unless a schema says
otherwise, so typos fail loudly.

### 1.1 Versioning

- Every document carries `schema_version` (semver). Current: `1.0.0` for all except the scenario result,
  `1.3.0` (additive: optional `summary.net_worth_end_mc_se`, plan 04 §2; `source_note`, plan 07 §B; goal readings,
  `delta_vs_reference`, `cash_low`, `break_even`, `text.conflict_lines`, plan 09 §7), the scenario request, `1.1.0`
  (options `compare_to` and `balances`; the engine accepts `1.0.0` and `1.1.0`), and the
  event catalogue, `1.2.0` (phase 2 templates; PhD salary, plan 07 §A). Contract files may differ in minor version; `validate-contracts` checks the major
  version only. `api.json` `enabled_phase` = 2.
- **Patch**: wording, descriptions. **Minor**: new optional fields, new enum values the consumer can ignore,
  new event templates. **Major**: removed/renamed fields, changed meaning or units, new required fields.
- A contract change = schema + examples + `contracts/CHANGELOG.md` entry in the same commit, and the
  frontend teammate is told before merging a major change.
- `test_contracts.py` validates every example against its schema and fails on any mismatch.

### 1.2 Conventions inside contracts

- Months `YYYY-MM`; dates `YYYY-MM-DD`; money in CHF as numbers (no strings), rounded to 2 decimals;
  shares and probabilities as fractions in `[0, 1]`; quantile keys `p5`, `p25`, `p50`, `p75`, `p95`.
- Ids: lowercase `snake_case` for catalogue ids (`zurich`, `computer_science`), node/event ids
  `^[a-z0-9_-]{1,40}$`.
- Option lists in `questionnaire.json` and `event-catalog.json` are either inline or
  `"options_source": "catalog:<kind>"`, resolved through `GET /catalog/options/{kind}`.

## 2. API service (`modelling/src/fintwin/api/`)

FastAPI app `fintwin.api.app:app`; run locally with
`uvicorn fintwin.api.app:app --reload --port 8000`. CORS allows `http://localhost:3000` and
`http://localhost:5173` (configurable in `modelling/config/api.json`).

| Method | Path | Request | Response | Notes |
|---|---|---|---|---|
| GET | `/health` | — | `{status, engine_version, contracts_version, reference_data_hash}` | hash = SHA-256 of all files in `reference-data/tables/` and `sources.csv` |
| GET | `/questionnaire` | — | `questionnaire.json` | |
| GET | `/catalog/events` | — | `event-catalog.json` | templates with `phase` > current enabled phase are omitted |
| GET | `/catalog/options/{kind}` | — | `[{value, label, group?, extra?}]` | kinds: `cantons`, `cities`, `fields_of_study`, `occupations`, `institutions`, `countries`, `profile_categories` (needs `?profile_id=`) |
| GET | `/profiles/dataset` | — | `[{profile_id, display_name, age, employment_status, city}]` | synthetic users for the demo picker |
| POST | `/profiles/dataset/{profile_id}` | optional `QuestionnaireAnswers` | `Profile` | builds or rebuilds |
| POST | `/profiles/upload` | multipart: `transactions` (CSV/JSON file), `answers` (JSON), optional `as_of_date` (plan 01 §2.1) | `Profile` | `profile_id = "U-" + first 8 hex of SHA-256(transactions bytes + canonical answers JSON + as_of_date)` |
| GET | `/profiles/{profile_id}` | — | `Profile` | 404 if not built |
| POST | `/scenarios/run` | `ScenarioRequest` | `ScenarioResult` | synchronous; target < 15 s |
| GET | `/sources/{source_id}` | — | source row + citation | |

Errors: body per `contracts/error.schema.json`: `{"error": {"code", "message", "details"}}`.
HTTP 400 malformed JSON, 404 unknown id, 422 validation (`INVALID_REQUEST`, `INVALID_PARAMS`,
`UNKNOWN_TEMPLATE`, `TOO_MANY_BRANCHES`, `PROFILE_INPUT_ERROR`), 500 `INTERNAL_ERROR` (logged with the
request id; message never leaks stack traces).

Storage: JSON files under `modelling/.cache/` (`profiles/`, `results/<request_hash>.json`). No database.
Same request → served from cache (results are deterministic). Cache key = SHA-256 of the canonical
request JSON + the profile content hash + the package version + a hash of `reference-data/` tables and
`modelling/config/` (a rebuilt profile keeps its id, so the id alone is not enough). The hashes cover only `*.csv`/`*.json` data
files, the event catalogue and request schema, and exclude `api.json` (server settings do not change results);
they are computed once when data is loaded, so key and data always match. Requests are size-checked from
`Content-Length` and while streaming (413), and JSON nesting errors return 400 `BAD_JSON`.

## 3. CLI (`fintwin.api.cli`)

```
python -m fintwin.api.cli profile --dataset P00001 [--answers answers.json] --out profile.json
python -m fintwin.api.cli profile --upload tx.csv --answers answers.json --out profile.json
python -m fintwin.api.cli run --request request.json --out result.json
python -m fintwin.api.cli validate-contracts
```

## 4. Working with the frontend teammate

1. Until the API exists (M6) the frontend builds against `contracts/examples/*.json` (serve them with any
   static server).
2. The frontend renders the questionnaire and scenario forms from `questionnaire.json` and
   `event-catalog.json`; it never hard-codes question or parameter lists.
3. Display rules the frontend must respect (part of the responsible-design criteria):
   - always show the `disclaimer` text and the `assumptions` list of the result;
   - probabilities at whole-percent precision at most;
   - label the expected path as "expected path (explanation)", not as "most likely future";
   - every number with a trace offers "where does this come from?" showing `formula` + `inputs` +
     citations from `sources`.
4. Result size: 16 branches × 5 balances × 5 quantiles × 360 months ≈ 150k numbers (≈ 2 MB). The frontend
   requests `output_resolution = "year"` for overview screens.

## 5. Acceptance criteria and tests

| Test | Checks |
|---|---|
| `test_contracts.py` | every example validates; every enum used in examples exists; questionnaire `maps_to` targets exist in `profile.schema.json` |
| `test_api.py` | every endpoint with FastAPI `TestClient`; responses validate against schemas; error bodies validate against `error.schema.json` |
| `test_cli.py` | CLI commands on the example request produce schema-valid files |

## 6. Open questions

1. Does the frontend need progress updates for long runs (then: background job + polling)? MVP: no.
