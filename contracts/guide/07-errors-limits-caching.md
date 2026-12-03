# 07 — Errors, limits, caching, CORS

## Error format

Every non-2xx response has this body ([schema](../error.schema.json)):

```json
{"error": {"code": "INVALID_PARAMS",
           "message": "node 'work_now', event 'job_now': parameter 'workload_pct' must be at most 100, got 150",
           "details": {"node_id": "work_now", "event_id": "job_now", "param": "workload_pct"}}}
```

- `message` is readable English; you may show it directly.
- `details` is machine-readable: use `node_id`, `event_id` and `param` to highlight the field in the
  scenario builder. **`param` is not always present** (e.g. a percentage out of range, or an unknown
  parameter, where `details.template` is given instead): then highlight the whole choice card of
  `event_id`, or the node of `node_id`.

| HTTP | `code` | When | What the UI does |
|---|---|---|---|
| 400 | `BAD_JSON` | body (or the `answers` part) is not valid JSON | bug in the frontend |
| 404 | `NOT_FOUND` | unknown profile, source, option kind or path; **also: scenario run for a profile that was not built yet** | build the profile (`POST /profiles/dataset/{id}`), then retry |
| 413 | `INVALID_REQUEST` | body larger than the limit (`details.limit_bytes`) | "file too large" |
| 422 | `INVALID_REQUEST` | request shape wrong: duplicate ids, offset outside the horizon, `start_month` before the profile, query parameter missing | show `message` |
| 422 | `INVALID_PARAMS` | a choice field is missing, out of range, not an allowed option, or unknown | highlight `details.param` of `details.event_id` |
| 422 | `UNKNOWN_TEMPLATE` | choice type not in the catalogue (a type of a phase that is not enabled yet is also rejected with a 422 whose message names the phase) | offer only types from `GET /catalog/events` |
| 422 | `TOO_MANY_BRANCHES` | more than 16 branches, **or more than 12 choices in one branch** (`details.node_id`) | limit scenarios and choices in the UI |
| 405 | `INVALID_REQUEST` | wrong HTTP method on an existing path | bug in the frontend |
| 422 | `PROFILE_INPUT_ERROR` | invalid answer or upload (missing required answers, wrong option, bad file) | show `message` next to the questionnaire or upload |
| 500 | `INTERNAL_ERROR` | bug in the backend | show "something went wrong", with `details.request_id` for the bug report |

### Examples

Real responses of the backend:

```text
422 {"error":{"code":"INVALID_PARAMS","message":"node 'work_now', event 'job_now': required parameter 'occupation_id' is missing","details":{"node_id":"work_now","event_id":"job_now","param":"occupation_id"}}}
422 {"error":{"code":"INVALID_REQUEST","message":"node 'work_now', event 'job_now': start_month_offset 70 is outside the horizon (0 to 59)","details":{"node_id":"work_now","event_id":"job_now"}}}
422 {"error":{"code":"INVALID_REQUEST","message":"duplicate node id 'work_now'","details":{}}}
422 {"error":{"code":"TOO_MANY_BRANCHES","message":"node 'root' has 18 children (branches); at most 16 are allowed","details":{"node_id":"root"}}}
422 {"error":{"code":"INVALID_REQUEST","message":"start_month 2020-01 must be after the profile's as_of_month 2026-12","details":{"reason":"START_BEFORE_PROFILE"}}}
422 {"error":{"code":"UNKNOWN_TEMPLATE","message":"unknown template 'fly_to_mars'","details":{"template":"fly_to_mars"}}}
422 {"error":{"code":"PROFILE_INPUT_ERROR","message":"required answer(s) missing for an uploaded ledger: about.age, about.canton, about.employment_status","details":{}}}
404 {"error":{"code":"NOT_FOUND","message":"profile 'P09999' not found; build it first with POST /profiles/dataset/{id} or POST /profiles/upload","details":{"profile_id":"P09999"}}}
400 {"error":{"code":"BAD_JSON","message":"the request body is not valid JSON: Expecting property name enclosed in double quotes: line 1 column 2 (char 1)","details":{}}}
```

## Limits

| Limit | Value | Where set |
|---|---|---|
| JSON body (`/scenarios/run`, `/profiles/dataset/{id}`, `answers`) | 1 MB | `modelling/config/api.json` |
| Upload file | 20 MB (~200,000 rows) | `modelling/config/api.json` |
| Branches per request | 16 | engine |
| Choices per branch | 12 | engine |
| Horizon | 12–360 months | request schema |
| Paths | 200–20,000 | request schema |
| Run time | ~1–4 s for 10 years; ~15 s for 30 years (4 branches) | — |

Runs are **synchronous**: the HTTP call returns when the result is ready. Show a spinner, and on long
horizons a text such as "simulating 2,000 futures per scenario…". Don't put a short timeout on the fetch
(use ≥ 60 s).

## Caching and determinism

- The same request on the same profile and data always gives **exactly the same result** (fixed random
  seed). The backend caches results on disk. A repeated request answers in ~10 ms with header
  `X-Cache: hit`.
- The cache key covers the full request (including `request_id`, so keep that constant or omit it), the
  profile's content, the engine version and the reference data. Rebuilding a profile with other answers
  therefore gives new results automatically.
- You may also cache results in the frontend (e.g. keyed by the request JSON). They never go stale for
  the same profile content.
- Changing `seed` gives a different but equally valid set of futures. Keep `seed: 0` so the numbers are
  stable between visits.

## CORS

Allowed origins: `http://localhost:3000`, `http://localhost:5173` (`modelling/config/api.json` →
`cors_origins`). Note: `http://127.0.0.1:5173` is a **different origin** and is not allowed unless you add
it. All methods and headers are allowed, and `X-Cache` and `X-Cache-Key` are exposed. Error
responses (also 413 and 500) carry the CORS headers too, so the browser shows the error body instead of a
CORS failure.

## Security note

There is no authentication: the API is for local development and demos. Profiles built from uploads (learned
amounts, answers and goals; not the raw transaction rows) are stored in `modelling/.cache/` on the machine running
the backend. Don't expose it on a public network with real
personal data.
