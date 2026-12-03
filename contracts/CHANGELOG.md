# Contracts changelog

## 1.2.0 — 2026-12-03 (event catalogue only: PhD salary)

- `event-catalog.json` 1.2.0: `start_studies` with `level = phd` is paid as a doctoral researcher according to the
  published salary scale (new reference table `doctoral_salaries`; SNSF national reference as fallback). The
  `side_income_mode` parameter no longer has a fixed `default`: the engine uses `keep_current` for Bachelor and
  Master and `none` for a PhD (a frontend that sends a value explicitly is unaffected). `duration_semesters`
  defaults to 8 semesters for a PhD (SNSF funding period, listed in `assumptions`). Help texts and effects updated. No schema change in the request or result; the result shows
  a new income item `salary:<event_id>` with its trace.

## 1.2.0 — 2026-12-03 (scenario result)

- `scenario-result.schema.json`: `schema_version` of a result is now `1.2.0`. New optional `source_note` (string or
  null, at most 400 characters) on `trace_input` and on `assumption`: where to find the number in the official
  publication (file, sheet, column, row), copied from the `notes` of the reference row used; for interpolated values the
  notes of the two base rows joined with " | ". Null when the input has no reference row. The engine always emits it
  (additive, minor; consumers that do not know it can ignore it).
- Salary traces (`start_job`, graduate and occupation salaries) now also list the published 25th percentile, median and
  75th percentile as separate inputs ("published 25th percentile (…)"), each with `source_id` and `source_note`. Trace
  only: no simulated number changes. `examples/scenario-result.example.json` regenerated. Requests, profiles and
  questionnaire stay at `1.0.0`.

## 1.1.0 — 2026-12-03 (scenario result only)

- `scenario-result.schema.json`: `schema_version` of a result is now `1.1.0`. New optional `summary.net_worth_end_mc_se`
  (same quantile keys as `net_worth_end`): Monte Carlo standard error of each end-net-worth quantile, from order
  statistics (plan 04 §2). The engine always emits it; consumers that do not know it can ignore it (additive, minor).
  Headline sentences now round the net-worth quantiles to the median's standard error when that is coarser than the
  usual step (plan 04 §7.3). `examples/scenario-result.example.json` regenerated. Requests, profiles and questionnaire
  stay at `1.0.0` (the event catalogue moved to `1.1.0` separately, see below).

## 1.0.0 — 2026-12-03

- First version: profile, questionnaire, questionnaire answers, event catalogue (phases 1–3), scenario
  request (decision tree), scenario result (series, summary, shock splits, drivers, expected path with
  traces, uncertainty breakdown, value of information, text), error body. Examples for all schemas.

## 1.0.0 — 2026-12-03 (example update)

- `examples/scenario-result.example.json` regenerated from engine output (P00001, example request); no schema change.

## 1.0.0 — 2026-12-03 (example update, rent carry-over)

- `examples/scenario-result.example.json` regenerated after the partial carry-over of the rent and health-insurance levels (plan 03 §7.3); no schema change.

## 1.0.0 — 2026-12-03 (example update 2)

- `examples/scenario-result.example.json` regenerated from engine output after the transport and spending-elasticity reference data were added; no schema change.

## 1.1.0 — 2026-12-03 (event catalogue only: phase-2 templates)

- `event-catalog.json` 1.1.0 (minor, new event templates): the phase-2 templates `change_workload`, `career_break`,
  `invest_monthly` and `buy_home` are now implemented by the engine and listed by `GET /catalog/events`
  (`enabled_phase` 2). Their parameters are unchanged; help texts and effects were added. No schema change in the
  request or result: `buy_home` uses the existing branch `status` value `infeasible` and `messages`.
- The contract check compares only the major version across documents, so documents may carry different minor versions.
