# 08 — Suggested frontend build plan

A proposal, not a prescription: the frontend teammate owns `frontend/` and its stack. Each milestone ends
with something that can be demoed. Each milestone also has checks, so you know it is done.

## F0 — Setup (half a day)

- Start the backend ([01](01-run-the-backend.md)); `GET /health` works from the browser (CORS).
- A small API client: `api(path, init)` that throws `body.error` on non-2xx ([README](README.md#ten-minute-quick-start)).
- Types: generate TypeScript types from the JSON Schemas in `contracts/`, e.g. with
  `npx json-schema-to-typescript contracts/scenario-result.schema.json > src/types/scenario-result.d.ts`
  (the same for `scenario-request`, `profile`, `questionnaire-answers`, `error`). Regenerate them when
  `contracts/CHANGELOG.md` announces a change.

**Done when:** the app shows the backend version from `/health`; types compile.

## F1 — Pick a person and see one result (1–2 days)

1. Person picker from `GET /profiles/dataset` (search and filters by status, age, city; the 4 suggested
   personas pinned on top, see [03](03-profile-and-questionnaire.md#suggested-demo-personas)).
2. On select: `POST /profiles/dataset/{id}` → a short "your twin" card: city, home, status, monthly income
   vs. spending (`confidence.net_flow_mean_chf`), confidence.
3. Run the example request with that `profile_id` ([`contracts/examples/scenario-request.example.json`](../examples/scenario-request.example.json)
   works for P00001) and show, for each branch: the label, `text.headline` and `text.comparison`, plus the
   disclaimer.

**Done when:** selecting P00001 shows four branches with their headline sentences; errors are shown as
`error.message`.

## F2 — Main result screen (2–3 days)

1. Fan chart of `series.cash` and `series.net_worth` per branch, with a branch selector; markers at
   `events[].start_month`.
2. Comparison table ([05](05-reading-the-result.md#branch-comparison-view-recommended)).
3. Goals with probabilities; "after the simulated period" for `in_horizon: false`. Per goal also the gap
   (`median_gap_chf`) and the range at the target date (`liquid_at_target`); conflict sentences
   (`text.conflict_lines`) on the branch the user looks at ([06](06-display-rules.md)).
4. With `options.compare_to` = the user's current path: `delta_vs_reference`, `text.comparison_reference`,
   `break_even.month` and `cash_low` as key figures ([05](05-reading-the-result.md)).
5. "Assumptions to check" (`assumptions[]`), warnings per branch, disclaimer.

**Done when:** all display rules in [06](06-display-rules.md) "Must" 1–4 and 7–9 are met.

## F3 — Scenario builder (2–4 days)

1. Load `GET /catalog/events`; one card type per template, form generated from `params` (types, options,
   `options_source` with `extra_options`, `default`, `min`/`max`, `show_if`, `required`).
2. Scenarios as a **flat list** (each = one child of the root) with up to 12 choices each; a month picker
   converted to `start_month_offset` ([04](04-scenarios-and-choices.md#timing)).
3. Generated ids (`s1`, `s1_e1`), human `label`s; client-side checks for required fields and ranges; the
   server's `INVALID_PARAMS` highlights `details.param` of `details.event_id`.
4. "Run": first with breakdown and value of information off (~1 s), then with them on.
5. Life Path design: one route per aspect chained into one leaf; route previews as extra leaves of the same
   request with `compare_to` = the current path ([04](04-scenarios-and-choices.md#aspects-and-routes-life-path-design)).

**Done when:** a user can build "Master at EPFL → graduate job in Zurich" vs. "Job now" vs. "Move to
Zurich (1 room)" without typing JSON, and see the results.

## F4 — Explanations (2 days)

1. Monthly budget per branch from `expected_path.line_items` (stacked by `class`).
2. "Where does this come from?" on each line item: segment `formula`, `inputs` table with origin and
   quality badges, citations from `sources[]` with links to the original publications
   ([05 → Sources](05-reading-the-result.md#sources-linking-every-number-to-the-original-publication)); a
   "Sources" list at the bottom of the result page.
3. "What drives the uncertainty" (`uncertainty_breakdown`), "What would make this clearer"
   (`value_of_information`), with a link to enter a known salary, and "What could go wrong"
   (`shock_splits`, `worst_decile_drivers`).

**Done when:** every amount in the budget view opens its explanation; every `source_id` resolves to a
citation.

## F5 — Questionnaire and own data (2 days)

1. Questionnaire rendered from `GET /questionnaire`: the 9 core questions first, the rest under "more
   details" ([03](03-profile-and-questionnaire.md#which-questions-to-show-first-recommended-for-version-1));
   pre-filled from the profile for demo people; on change → rebuild the profile with **all** answers the
   user changed so far (see [03](03-profile-and-questionnaire.md#a-demo-person)), then rerun.
2. Upload: file + answers as multipart ([02](02-api-reference.md#7-post-profilesupload)); show
   `PROFILE_INPUT_ERROR` messages next to the form.

**Done when:** for P00001, changing the risk tolerance and then the goal keeps both changes in the
rebuilt profile; changing "home" from 1 to 2 rooms changes the rent after a **move** (e.g. the Zurich branch
of the example), not in "nothing changes"; an upload of a demo person's exported rows produces a `U-…`
profile with `history.months_used` > 0.

## F6 — Polish

Loading states for 1–15 s runs; table views of the charts (accessibility); a "today's money" toggle
(`net_worth_end_real`); an "about this calculation" footer (`engine_version`, `reference_data_hash`,
`n_paths`, `seed`).

## Demo script (for the presentation)

1. Pick Alexia (P00001), a student in Lausanne. Show what the twin learned (income vs. spending,
   confidence 82 %).
2. Compare "job now" vs. "master at EPFL, then a job" vs. "PhD at EPFL, then a job" (recipe 1 in
   [04](04-scenarios-and-choices.md#recipes-copy-and-adapt), `compare_to` = job now). Show the fan chart, the
   goal chances and the conflict sentence: emergency savings by 2029 fall from 95 % to 1 % with the Master's,
   to 57 % with the PhD, which is paid by the published EPFL scale (open its source).
3. Open the Zurich rent: formula, official FSO source, "your rent level partly carried over".
4. Show "what drives the uncertainty" (the future salary) and "knowing the salary would narrow it by
   CHF 18,000". Enter a salary offer and rerun.
5. Show the assumptions and the disclaimer.
