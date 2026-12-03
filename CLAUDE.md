# CLAUDE.md

## Working agreement

- **No code without an agreed plan.** Before writing or changing any code, first write or extend a plan file in
  `plans/` and go through it together. Start coding only after the plan is explicitly approved. Questions like
  "would this work?" or "what method should we use?" are requests for analysis, not for code.
- Plans are the source of truth (`plans/README.md`). If you must deviate, change the plan in the same commit and
  add a line to the decision log in `plans/00-overview.md`.

## Project

- AI Financial Twin challenge (see `README.md`). Provided material is read-only: `Data/`, `docs/`, `evaluation/`,
  `examples/`, `faq/`, `resources/`, `starter-kit/`, root `README.md`.
- Start every task by reading `plans/00-overview.md`, then the plan for the part you touch.

| Folder | Content | Owner |
|---|---|---|
| `plans/` | agreed plans 00–06 | modelling owner |
| `contracts/` | shared JSON schemas, questionnaire, event catalogue, examples | modelling owner + frontend teammate |
| `reference-data/` | sourced reference tables (plan 02) | modelling owner |
| `modelling/` | general twin model, Python package `fintwin` (plans 01, 03–06) | modelling owner |
| `frontend/` | user interface | frontend teammate |
| `research/` | background material, not used by code | — |
| `twin/` | first prototype, frozen; do not import from it | — |

## Conventions (details in plans/00-overview.md §4)

- Python 3.12, numpy/pandas/scipy, FastAPI. CHF, monthly steps, months as `YYYY-MM`.
- Deterministic: all randomness through named random streams with the request seed.
- Never invent reference values; every value has a `source_id` (plan 02).
