---
noteId: "47a69f70ef6a11f18b500b58daed47eb"
tags: []

---

# 10 — demo2: use more of the twin's result

Agreed with the owner on 2026-12-03 ("fix 1–3"). Front end only (`frontend/demo2/index.html`); no backend or
contract change.

## Why

demo2 asked the twin only for net-worth quantiles and goal probabilities (`include_expected_path`,
`include_uncertainty_breakdown`, `include_value_of_information` all `false`). The result already carries the
explanations, the risk splits and the value of information. They serve the judging criteria directly:
explainability (Responsible AI), risk appetite (focus area) and the salary-offer loop (Innovation).

## How

- **Detail run on demand.** The batched runs for goal scoring stay as they are (fast, many branches). When a
  choice sheet opens, one extra request runs only that scenario (+ baseline) with the three options on and
  `output_resolution: "year"`. Measured: ~5 s, ~160 KB for Aline (P00911), 10 years. Cached in memory and in
  local storage under the same key as the scenario, so the second opening and the offline fallback are instant.
- **1 · "What would make this clearer"** (value of information + uncertainty breakdown): the largest source of
  uncertainty as bars; for a `known_salary:*` item that belongs to this choice, an input "Have an offer? Enter
  the gross salary" that sets `f.sal`, runs again and shows the 90 % range before → after.
- **2 · "Where does the money go"** (expected path): monthly budget one year after the choice starts, in and
  out, each line expandable to its formula and inputs with origin/quality badges and links to `sources[].url`.
- **3 · "What could go wrong"**: `shock_splits` (with the result's note that job loss is an upper bound),
  `cash_low_p5`, `p_cash_negative_end`, and the top driver of the worst 10 % of futures.
  `p_cash_negative_ever` is not shown: for a person already at the credit limit it is always 100 %.
- Display rules (guide 06): amounts rounded, probabilities never 0 % / 100 %, `disclaimer` stays visible.

## Done when

The three blocks appear in a choice sheet against the live backend, the salary input narrows the range, and
nothing breaks when the backend is offline (saved result or a short "not available" line).
