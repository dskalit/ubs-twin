# Contracts

Shared data formats between the model (`modelling/`) and the frontend (`frontend/`).
Rules and versioning: [plans/05-interfaces-and-api.md](../plans/05-interfaces-and-api.md).

| File | Purpose |
|---|---|
| `profile.schema.json` | What the twin knows about a person (output of the profile builder) |
| `questionnaire.json` | The questions the frontend renders (sections, types, options, conditions, mapping) |
| `questionnaire-answers.schema.json` | Answers the frontend sends |
| `event-catalog.json` | Choices a user can add to a decision tree, with their parameters |
| `scenario-request.schema.json` | A decision tree to simulate |
| `scenario-result.schema.json` | Simulated futures, explanations, sources |
| `error.schema.json` | Body of every API error |
| `examples/` | One valid example per schema (Alexia, horizon 60 months, yearly points) |

## Notes for the frontend

- **Start with the [frontend integration guide](guide/README.md)**: how to run the backend, every endpoint,
  the questionnaire, the choices, every result field, display rules and a build plan.
- `examples/scenario-result.example.json` is real engine output for the example request (demo person P00001);
  `examples/profile.example.json` and the other examples are valid documents with exact shapes.
- `options_source: "catalog:<kind>"` → fetch `GET /catalog/options/<kind>`; `depends_on` filters the options
  by the answer of another question (`filter_key` is a field of each option, e.g. `canton` for cities).
- `show_if` hides a question/param unless the referenced answer is in the list. `_system.has_transactions`
  is not a question: it is true when the user uploaded transactions or picked a synthetic profile.
- `extra_options` in `event-catalog.json` are appended to the options from `options_source`.
- Display rules (always show the disclaimer and assumptions, whole-percent probabilities, label the
  expected path as an explanation): plan 05 §4.

## Changing a contract

Schema + examples + `CHANGELOG.md` in one commit; bump `schema_version`; tell the frontend teammate before a
major change. All examples must validate (`python -m fintwin.api.cli validate-contracts` once the package
exists).
