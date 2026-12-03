# modelling — the general Financial Twin model (`fintwin`)

Turns any user's transactions and questionnaire answers into a Bayesian profile, combines it with sourced
reference data, and simulates decision trees of life choices with Bayesian Monte Carlo.

**Status:** implemented (profile, reference data, engine, analysis, API; validation reports in `validation/reports/`).
Plans: [plans/README.md](../plans/README.md). Frontend integration: [contracts/guide/README.md](../contracts/guide/README.md).

| Folder | Plan | Content |
|---|---|---|
| `src/fintwin/profile/` | [01](../plans/01-profile.md) | transactions + questionnaire → profile |
| `src/fintwin/reference/` | [02](../plans/02-reference-data.md) §7 | reference tables: loading, lookups, fallbacks, citations |
| `src/fintwin/events/` | [03](../plans/03-scenario-engine.md) §4 | event templates (start_studies, start_job, move, …) |
| `src/fintwin/engine/` | [03](../plans/03-scenario-engine.md) | decision tree, random streams, monthly simulation |
| `src/fintwin/analysis/` | [04](../plans/04-analysis-and-explainability.md) | goals, deltas, uncertainty breakdown, value of information |
| `src/fintwin/explain/` | [04](../plans/04-analysis-and-explainability.md) §7 | traces, citations, text |
| `src/fintwin/api/` | [05](../plans/05-interfaces-and-api.md) | FastAPI service and CLI |
| `config/` | all | model settings as data (category map, priors, engine defaults) |
| `tests/` | [06](../plans/06-validation-and-testing.md) | unit, contract, golden, sanity tests |
| `validation/` | [06](../plans/06-validation-and-testing.md) §5–7 | generality, calibration and Monte Carlo error reports |
