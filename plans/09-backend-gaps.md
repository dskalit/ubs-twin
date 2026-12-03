---
noteId: "40ee31c0ef6a11f18b500b58daed47eb"
tags: []

---

# 09 — Backend gaps for the Life Path frontend

Status: **analysis (2026-12-03); §7 approved by the owner on 2026-12-03 ("fix all the things you deem important for now")**. Owner: modelling owner (Nicola). No code, contract or plan was changed.
Inputs: `plans/08-frontend-nic.md`; Daria's `FRONTEND_DESIGN.md` (branch `origin/frontend-life-path`, sections 3, 4, 5, 9,
10); `plans/00`, `05`; `contracts/guide/09`; `plans/backlog.md`; code in `modelling/src/fintwin/{api,engine,events,
analysis,explain,profile}`; `contracts/examples/`. Nothing was run (no API, no install); every statement below comes
from reading code and contracts. Where a claim is not confirmed by a run, it says so.

Reading key. **Has** = the backend does it. **Partly** = a workaround exists or the pieces exist. **Lacks** = nothing
in the code. Contract impact: none / minor (new optional fields, new endpoints) / major (renamed or removed fields).
Effort: S = under half a day, M = 1 to 3 days, L = more than 3 days.

## 0. Status after the final round (2026-12-03, merged on main)

| ID | Status |
|---|---|
| G1 aspects and routes | **Done (guide):** `contracts/guide/04` "Aspects and routes" |
| G4 goal readings and conflicts | **Done:** `goals[].liquid_at_target`, `median_gap_chf`, `month_median_reaches_target`, `text.conflict_lines[]` (result 1.3.0) |
| G5 route vs route | **Done:** `options.compare_to`, `summary.delta_vs_reference`, `text.comparison_reference`, `summary.cash_low`, `summary.break_even` (request 1.1.0, result 1.3.0) |
| G6 compact series | **Done:** `options.balances` |
| G9 questionnaire only | **Works (tested), guide updated:** header-only CSV + `as_of_date`; income and rent answers not used yet |
| G2, G3, G7, G8, G10–G17 | Open (unchanged below) |

Pitch story check (P00001, home deposit CHF 60,000 by 2033-12, emergency savings CHF 12,800 by 2029-12,
`compare_to` = job now): the PhD (paid, plan 07 §A) does **not** clash with the home goal (99 % vs 92 %); the
conflict is the Master's vs. emergency savings (1 % vs 95 %); the PhD lowers it to 57 %. §4 item 1 below predates
the PhD salary.

## 1. Summary

- The core path (profile, catalogue, scenario tree, fan chart data, goal probabilities, explanations) is there and
  matches plan 08 modules `profile`, `choices`, `money`, `uncertainty`, `explain`.
- What Daria's design asks for beyond that falls in three groups:
  1. **Reading layer for goals and routes** (conflict sentences, shortfall, route-vs-route comparison): small
     additions, high value for the pitch (G4, G5).
  2. **Life-path mechanics** (aspects with routes, time passing, uncertain outcome branches): need engine or API
     design (G1, G2, G3).
  3. **Product features** (Bills, raw bank files, accounts, languages): not needed for the pitch (G8 to G12).
- Several things the design lists as backend work already exist in part: the 10-90 band (request quantiles
  `[10,50,90]`), per-route goal probabilities, fast previews (`n_paths` from 200, `include_*` switches), and a
  profile without transactions at library level.

## 2. Table 1: already in the backend, not yet in the frontend

Checked in `contracts/examples/scenario-result.example.json`, `analysis/`, `api/`. "Module" = plan 08 §3.

| Feature | Endpoint or field | Module that should use it |
|---|---|---|
| Typical monthly money flow, per line item, with formula, inputs and sources per segment | `branches[].expected_path.{months,balances,line_items[].segments[]}` | `explain` (budget by class, "where does this come from") |
| What drives the spread (shares per group: salary, shocks, habits, macro) | `branches[].uncertainty_breakdown.{total_sd_chf,sources[],interaction_share}`, `text.uncertainty` | `uncertainty` |
| What would narrow it (sd reduction in CHF, goal probability ranges) | `branches[].value_of_information[]` | `uncertainty` |
| "What could go wrong": paths with and without a shock | `branches[].shock_splits[]` (`share_of_paths`, medians with and without) | `uncertainty` |
| What the worst 10 % have in common | `branches[].worst_decile_drivers[]` | `uncertainty` |
| Monte Carlo standard errors (round amounts, "no change shown below 2 SE") | `summary.net_worth_end_mc_se`, `goals[].mc_standard_error` | `money`, `uncertainty` |
| Today's money | `summary.net_worth_end_real` | `money` (toggle) |
| Cash stress | `summary.p_cash_negative_ever`, `p_cash_negative_end`, `median_months_cash_negative`, `cash_low_p5` | `money` (lowest month, months below floor: partly, see G5) |
| Comparison with "nothing changes" | `summary.delta_vs_baseline.{net_worth_end_median_difference,p_better_than_baseline,goal_probability_differences}`, `text.comparison` | `money` |
| Branch status and messages (`infeasible` for `buy_home`) | `branches[].status`, `messages[]` | `path`, `money` |
| Warnings per branch with codes | `warnings[].{code,message,branch_id}` | `explain`, `path` (badges) |
| All assumptions with quality (placeholder, estimate), origin, `used_in` | `assumptions[]` | `explain` |
| Source detail with licence and attribution | `sources[]`, `GET /sources/{source_id}` | `explain` |
| How well the twin knows the person; projection after 6 more months; own-data share per branch | `confidence.{overall,projected_overall_after_6_more_months,habits_share_by_branch}`, `Profile.confidence.by_category` | `profile` (Twin tab) |
| Net flow with 90 % interval | `confidence.net_flow_mean_chf`, `net_flow_ci90_chf` | `profile` |
| Profile warnings, peer group, per-category stream (mean, sd, months observed, prior weight, personal factor) | `Profile.{warnings,peer_group,categories[]}` | `profile`, `explain` |
| Planned spending changes from the questionnaire | answers `habits.planned_changes` | `profile` |
| Goals with priority, edited through the questionnaire | answers `goals.list` (`priority` high/medium/low) then `POST /profiles/dataset/{id}` | `profile` (survey) |
| Cache hit and key | response headers `X-Cache`, `X-Cache-Key` (exposed to CORS) | `app` (loading label) |
| Output size control | `options.output_resolution` (`year` or `month`) | `money` |
| Fast previews | `n_paths` (min 200) and `options.include_{expected_path,uncertainty_breakdown,value_of_information}` | `path`, `choices` (route preview) |
| 10-90 band | `options.quantiles: [10,50,90]` gives keys `p10,p50,p90` (`analysis/summary.py`) | `money` (see G6) |
| Server-side validation errors with fields | `INVALID_PARAMS`, `UNKNOWN_TEMPLATE`, `TOO_MANY_BRANCHES`, `START_BEFORE_PROFILE` | `choices` |
| Engine version and data hash | `/health`, `engine_version`, `reference_data_hash` | `explain` footer |

## 3. Table 2: missing in the backend

Each row was checked in code. "Exists today" names the file that proves it.

| ID | Need | Screen | Exists today | Proposed change (contract impact) | Effort | Blocks (frontend module) |
|---|---|---|---|---|---|---|
| G1 | **Aspect and route model.** Aspects (study, career, housing, investing) with several routes each, all combinable; preview of one route against the current path. | 3.2 Path, 3.3 editor | **Partly.** The request is a tree of alternatives; each root-to-leaf path is one branch (`engine/request.py` `enumerate_branches`). Limits: 16 leaves per tree and 12 events per branch (`config/engine.json`). Routes of three open aspects with 4 x 3 x 3 options would be 36 leaves. No aspect id, no route concept. Event kinds are enough for study, job, move, invest, buy_home, gap year (`events/`). | Frontend compiles the chosen routes into **one chain** (one leaf) and runs the preview route as a **second request** (cache makes repeats free). Optional later: `variants` on a node, "swap one subtree", result keyed by variant (minor). Document the pattern in `contracts/guide/04`. | S now (docs), M later | `path`, `choices` |
| G2 | **Uncertain outcome branches with probabilities** (sublet example: 55 / 30 / 15 %). Expected and worst case per route. | 3.3, section 4 | **Lacks.** Children of a node are alternatives, not chances; no `probability` field in `scenario-request.schema.json`. Quantiles of separate leaves cannot be mixed correctly after the fact. Daria's `demo2` fakes it with three leaves and placeholder weights (client side). | Optional `chance` group on a node: children carry `probability` (fractions summing to 1, listed in `assumptions[]` as `quality: placeholder` unless sourced). Engine assigns each path to one child with a named stream (so paths stay paired), result adds one mixed branch plus the child branches (minor). Weights are user or assumption inputs, never invented by the backend. Interim: show the three leaves side by side, no mix. | L | `path` (ghost trails with likelihood) |
| G3 | **Time passes.** "Next 6 months" or real time: locked past aspects, results from a new as-of month. | 3.8, 3.2 | **Partly.** `start_month` may be later than `as_of_month + 1`, but the engine only shifts age: opening cash is still `profile.state.cash_chf` of the old as-of month (`engine/step.py:234`, `engine/timeline.py:79,106`). Events cannot lie in the past (`start_month_offset >= 0`). Dataset profiles cannot change `as_of_month`; only uploads take `as_of_date` (`api/service.py build_upload`). Workaround: rebuild the profile with answers (`money.cash_today_chf`, `money.investments_chf`) set from the median of the previous result at that month. | New request field `advance_months` (or `opening_state` taken from the baseline or chosen path at month t, expected values) so that start state, age and indices move together; result states the state it started from. Minor. Past locks stay a frontend rule. Decision needed first (open question 2). | M | `path` (locking), `profile` |
| G4 | **Per-route goal readings in plain sentences, goal conflicts list.** "Buy a home by 2031: not reached on this route (CHF 38,400 of 60,000)", `deltaMonths`, `shortfall`, `reachedOn`. | 3.3, 3.5, 9 | **Partly.** `summary.goals[].probability` per branch and `text.goal_lines` ("Chance of reaching X by Y: p %") exist (`analysis/goals.py`, `explain/text.py`). `delta_vs_baseline.goal_probability_differences` exists. No shortfall, no quantiles of liquid assets at the target month, no first month a goal is reached, no conflict flag, no sentence that names a route. A goal is "liquid assets >= target at target month" only. | Per goal add optional `liquid_at_target` quantiles, `median_shortfall_chf`, `month_median_reaches_target`; per branch `text.conflict_lines[]` for goals whose probability falls against a comparison branch by more than a configured threshold (threshold in `config/engine.json` with `_why`). All sentences from templates in `explain/text.py`, numbers from the engine (no LLM). Minor. Avoid the word "reached" as a yes or no: say probability. | M | `money`, `path` (flags, "!" badge, ghost dots) |
| G5 | **Route vs route (or vs current path) comparison**, lowest month, break-even month. | 3.3 mini chart, 3.5 key figures | **Partly.** Paired deltas exist only against the baseline (`analysis/goals.py paired_delta`). Two requests with the same seed are comparable on the frontend only by subtracting medians (not paired). `series.cash.p50` gives a lowest month; no `break_even` anywhere. | Request option `compare_to: <branch_id>` adds `delta_vs_reference` (same shape as `delta_vs_baseline`, paired paths, MC standard error as in backlog 8b). For two chained requests: `reference_run` input is not possible, so keep both routes in one request (G1). Add `summary.cash_low_month` (month of the lowest median) and `summary.break_even_month` (first month the compared branch's median net worth exceeds the reference). Minor. | M | `money` |
| G6 | **10-90 band in compact form for a fan chart.** | 3.5 Money | **Has, with waste.** `options.quantiles=[10,50,90]` works. Every branch still returns five balances (cash, investments, debt, net worth, liquid). 16 branches x 5 x 5 quantiles x 360 months is about 2 MB (plan 05 §4). | Optional `options.balances: ["liquid","net_worth"]` to drop unused balances (minor). Decide the band: design says p10-p90, plan 08 says p5-p95; both can be requested. | S | `money` |
| G7 | **Route assumptions editable per template.** Salary, tuition, rent, duration, shown and edited in the sheet; edit re-runs. | 3.3 Assumptions | **Partly.** Editable inputs come from catalogue params: `known_gross_annual_salary_chf`, `duration_semesters`, `side_income_monthly_chf`, `price_chf`, `down_payment_chf`, `moving_cost_chf`, `workload_pct`, `amount_chf` (`contracts/event-catalog.json`). Missing: tuition per semester, rent per month of the new home (only `housing_rooms`), job start-up costs. Workaround for rent: `recurring_change` on the rent category. Result `assumptions[]` rows have no link to the param that changes them. | Add `assumptions[].param: {event_id, param_id}` where an event param overrides the value (minor). Add optional override params to `start_studies` (`tuition_per_semester_chf`) and `move` (`rent_monthly_chf`) (catalogue minor, engine S each, traced as `user_input`). Route presets with names and blurbs stay in the frontend. | M | `choices`, `explain` |
| G8 | **Recurring payments and subscriptions with a suggested saving and reason** (Bills). | 3.6 Bills | **Lacks detection by merchant.** The synthetic ledger has generic descriptions ("Synthetic groceries purchase") and no merchants (`Data/synthetic-transactions.csv`); the upload `description` is optional and unused by the categoriser. Partly there: `Profile.categories[]` has fixed streams (`stream.mean_chf`, `months_observed`) for rent, health insurance, telecom and others. Applying a saving works already: `recurring_change` (percent or CHF/month on a category). No suggestion data (deductibles missing: backlog 10; mobile plans, streaming prices: no table). | `GET /profiles/{id}/recurring` returning `{category, label, monthly_chf, cadence, months_observed, source: "account"}` from the existing streams (minor, M). Suggestions with a saving need sourced reference tables (plan 02: every value has a `source_id`); until then, no suggestion list, and the frontend must not use mock rows as if they were data. A reason sentence comes from templates, not an LLM. | M (list), L (suggestions) | Bills (not in plan 08) |
| G9 | **Start without transactions (questionnaire only)**, set a name. | 3.1 onboarding | **Partly.** Library: `test_no_transactions_is_prior_only_and_needs_a_date` (`tests/test_builder.py:106`) shows a prior-only profile works when `as_of_date` is given; guide 09 says "not supported". API: `/profiles/upload` requires a `transactions` file part (`api/app.py`); an empty CSV with the header might work, not tested. `display_name` is not passed by `build_upload`, so a typed name cannot be stored. | Test the empty-header upload with `as_of_date`; if it works, update guide 09; else make `transactions` optional and add optional `display_name` (minor). Also state the confidence for a prior-only person in the answer. | S | `profile` (onboarding) |
| G10 | **Progress for long runs** (up to 15 s for 30 years; `tests/test_performance.py` allows 4 s for the engine and 25 s for engine plus analysis on nine branches of 120 months). | all runs | **Lacks.** `POST /scenarios/run` is synchronous and cached (`api/service.py`). Open question in plan 05 §6 (answer: no). Preview mode (G1, fast flags) shortens most waits. | Only if the frontend needs it after M3: `POST /scenarios/jobs` returns an id, `GET /scenarios/jobs/{id}` returns `{state, branches_done, branches_total}` (minor). Until then: spinner, 1000-path previews, 10-year horizons. | M | polish (M5) |
| G11 | **Raw bank exports** (merchant text, no category). | upload | **Lacks.** Uploads need our category per row (`profile/ingest.py` `REQUIRED_COLUMNS`); backlog 15. | Rule-based keyword categoriser plus a correction step. | L | none in plan 08 |
| G12 | **Accounts and login.** | all | **Lacks** (guide 09, backlog 16). Profiles live under their id in `modelling/.cache/`. | Out of scope. Frontend keeps `profile_id` in local storage. | L | none |
| G13 | **Languages.** | all | **Lacks.** All `text`, `label`, `description` are English (`explain/text.py`, `explain/templates.py`). | Option A: a `lang` request option and a template table per language. Option B (cheaper): add structured form `text_parts: {template_id, args}` next to each sentence so the frontend can translate. Minor. Only if the pitch needs German or French. | M | none now |
| G14 | **Life areas the design lists but the catalogue lacks.** Move abroad, Family, Car, Business, Pillar 3a. | 3.4 Add an aspect | **Partly.** Phase 3 `have_child` and `scholarship` are hidden (`enabled_phase = 2`). Abroad: catalogue has `countries`, template not enabled (guide 09). No template for car, own business or pillar 3a (nothing found by search in `events/`, `reference-data/`). Car can be approximated with `one_off` plus `recurring_change`; gap year is `career_break`. | Do not show the aspects the catalogue does not return (plan 08 §1.2). New templates need sources (plan 02) and a plan 03 change. | L each | `choices` (grid shows only what exists) |
| G15 | **Profile fields with source and confidence per field** ("survey / document / account / default", `ownDataShare`). | 3.7 Twin | **Partly.** `Profile.confidence.by_category`, `categories[].months_observed` and `prior_weight`, `habits_share_by_branch` exist. No per-field source tag, no `updated` date, no document or account feed. | Derive "own data share" from `1 - prior_weight` per category on the frontend and label it so, or add `Profile.field_sources[]` (minor). Documents and account activity are not modelled; do not show them. | S to M | `profile` |
| G16 | **Goal weight and "most important" flag** (design: `weight`). | 3.1 | **Partly.** `priority` high, medium, low per goal; no numeric weight; the twin has no goal ranking. | Map "most important" to `priority: high`. A numeric weight is not needed unless the "best fit" rule exists (see §4). | none | `profile` |
| G17 | **Sentence fields filled by an explanation layer.** Design §9 lets an LLM fill `sentence`. | 3.3, 3.5 | Plan 00 forbids an LLM in the calculation path; text must restate engine numbers. `explain/text.py` already does it by templates. | Keep templates (G4). If an LLM ever words text, it works only from the result JSON and is never part of the cache or contract. | none | none |

## 4. Priorities

### Needed for the pitch demo (Alexia or P00911, Master vs PhD vs home goal)

1. **G4** goal readings and conflicts. The built-in pitch story is "the PhD route clashes with the home goal". Without
   `shortfall` and a conflict sentence the frontend would compute numbers outside the backend.
2. **G5** route vs current path (paired delta, lowest month). The editor preview needs "current path vs this route".
   Stopgap: both routes as two leaves of one request, compare the `liquid` quantiles.
3. **G1** pattern for aspects and previews. Needs a decision and a guide page, not code: chain of chosen routes, one
   preview request, 16-leaf limit. This unblocks `path` and `choices` right away.
4. **G7** assumption-to-param link, if the sheet shows editable assumptions. Stopgap: edit event params from the
   catalogue forms.
5. **G6** only if payload or speed hurts (one line in a request; S).

### Can wait

- **G2** uncertain outcomes. Strong demo value (sublet), but needs engine design. Interim: three leaves, no mixed result, label the weights as placeholders if shown at all.
- **G3** time passes. Needed only if the "next 6 months" button stays in the pitch (design open question 4). Workaround: rebuild the profile with new cash answers.
- **G9, G10, G13, G15** polish and onboarding variants.
- **G8** Bills, **G11**, **G12**, **G14**: product features, not in plan 08. Bills stays "not in the model yet".

### "Best fit for your goals" tag (design §2)

This is a conflict with the rule that the twin never recommends (`plans/00` non-goals, plan 08 §6 question 2). It is
not designed here. If the owner and Daria decide to allow it, it needs a numeric goal weight (G16), a printed rule and
a decision-log entry in `plans/00-overview.md`. Until then: no tag, equal vividness for all routes.

## 5. Suggested order if the owner approves

1. Decide G1 pattern and G3 meaning (no code). Update `contracts/guide/04` and `09`.
2. G9 test (S), G6 (S).
3. G4 and G5 as one contract minor (result 1.3.0): goal extras, `compare_to`, `cash_low_month`, `break_even_month`.
4. G7 (catalogue 1.3.0).
5. G2 and G3 only after a short plan section in `plans/03` (engine) and `plans/05` (API), then approval.

Every item needs a plan change first (`CLAUDE.md` working agreement) and an entry in `contracts/CHANGELOG.md`.

## 6. Open questions for the owner

1. **Pitch scope.** Is the demo person P00911 (Daria's demo2) or P00001 / Alexia? The design is written for Alexia (21,
   EPFL); the data person differs, so aspect years and default routes change.
2. **Time passing (G3).** Is "next 6 months" in the pitch? If yes: advance the state from expected values of the chosen
   path, or from the median of a simulation, and who shows the "as of" month to the user?
3. **Goal reading (G4).** What counts as a conflict: probability below which level, or a drop of how many points against
   the current path? Needs one configured threshold with a reason (config rule: `_why`).
4. **Uncertain outcomes (G2).** Are user-entered probabilities acceptable, shown as assumptions with
   `quality: placeholder`? Or sourced shares only (e.g. a statistic for sublet exits)? The backend must not invent them.
5. **Band.** p10-p90 (design) or p5-p95 (plan 08, display rules require at least p5-p95)? `contracts/guide/06` says at
   least p5-p95; a p10-p90 band would be a deviation to record in the decision log.
6. **Bills (G8).** Show only the fixed streams from the profile as "recurring costs" (honest, no suggestions), or leave the
   screen out? Mock subscription rows (gym, streaming) would be invented data and conflict with plan 02's rule.
7. **Questionnaire only (G9).** Should onboarding without transactions be supported for the pitch? If yes, who tests the
   empty-ledger upload and updates guide 09?
8. **Languages (G13).** English only for the pitch?
9. **Best-fit tag.** Final answer on the conflict above (plan 08 §6 question 2).
10. **Preview speed.** Is a 1000-path preview with `include_*` off acceptable for the editor (cached full run on
    "Choose this route")? The design wants a re-run about 150 ms after typing; the engine needs seconds. Debounce 150
    ms will not hold; a "run" button or 600 ms debounce is more realistic.

## 7. Approved for the final round (2026-12-03)

Defaults chosen by the modelling owner's coordinator for the open questions (owner delegated: "fix all the things you
deem important"): conflict threshold 15 percentage points plus 2 standard errors (Q3); default band stays p5-p95, the
frontend may request `[10,50,90]` (Q5); nothing in the backend depends on the demo person (Q1). G2, G3, G7, G8, G10 to
G17 stay open.

**Check of §3 claims (run, not only read).** G9: an upload whose CSV has only the header `date,amount_chf,category`,
with `as_of_date` and the usual required answers (incl. `money.cash_today_chf`), builds a prior-only profile
(confidence about 0.06, warnings `INSUFFICIENT_HISTORY`, `ASSUMPTION`) and runs the example scenario. So G9 needs only
the guide. `display_name` stays unsupported.

### 7.1 G1 and G9: guide only (no code)

- `contracts/guide/04`: section "Aspects and routes": the frontend compiles the chosen routes of all aspects into one
  chain (one leaf: events in time order), runs the current path and each route preview as leaves of **one** request
  where possible (paired, same seed, at most 16 leaves and 12 events per leaf), else as separate requests with the same
  seed (then differences are not paired; say so). Preview: `n_paths` 500-1000, `include_*` off.
- `contracts/guide/03` and `09`: questionnaire-only start = upload of a header-only CSV with `as_of_date`.

### 7.2 G4: goal readings (result 1.3.0, additive)

Per `summary.goals[]` item, when `in_horizon` (null otherwise):
- `liquid_at_target`: quantiles of liquid assets at the target month, same keys as `net_worth_end`.
- `median_gap_chf` = `target_chf − median(liquid at target)` (positive = short, negative = above target).
- `month_median_reaches_target`: first month `YYYY-MM` in which the median of liquid assets is ≥ `target_chf`, null if
  never within the horizon.

`summary.delta_vs_baseline.goal_probability_differences[]` items get `mc_standard_error`: sd of the paired
difference of the success indicators / sqrt(N) (paths are paired by common random numbers).

`text.conflict_lines[]` (always present, may be empty): one sentence per goal whose probability on this branch is lower
than on the comparison branch (`compare_to` if given, else the baseline) by at least `goal_conflict.min_drop_pp`
(config `engine.json`, 15, with `_why`) **and** by more than 2 standard errors of the paired difference. Template
(in `explain/text.py`): "'<goal>' by <month>: chance <p> % on this path vs <q> % on '<reference label>'
(<d> points lower)." Probabilities formatted as in plan 04 §7.3 (`<1 %`, `>99 %`). No "reached / not reached" wording.
The baseline itself and the reference branch get no conflict lines against themselves.

### 7.3 G5: comparison with any branch (request 1.1.0, result 1.3.0)

- Request `options.compare_to`: a branch id of the same request (`baseline` or node ids joined by `/`), optional.
  Unknown id → `INVALID_REQUEST` with `details.param = "options.compare_to"`. Part of the cache key (it is in the request).
- Result per branch: `summary.delta_vs_reference` (null if no `compare_to` or for the reference branch itself) with the
  same fields as `delta_vs_baseline` (paired paths) plus `reference_branch_id`; `p_better_than_reference` instead of
  `p_better_than_baseline`. `text.comparison_reference` (null if none): template like `text.comparison`.
- Result per branch, always: `summary.cash_low` = `{month, median_chf}` (month of the lowest median cash over the
  horizon, monthly data, not the output resolution); `summary.break_even` = `{against, month}`: `against` = the
  `compare_to` branch if given else `baseline`; `month` = first month from which the median of the paired net-worth
  difference (this branch − against) stays ≥ 0 until the end, null if never; null for the `against` branch itself.

### 7.4 G6: choose the balances (request 1.1.0, result 1.3.0)

Request `options.balances`: subset of `cash`, `investments`, `debt`, `net_worth`, `liquid` (default all five). `series`
then contains `months` plus only those keys; the result schema makes the five keys optional (only `months` required).
Summaries are unchanged (computed on all balances).

### 7.4a Implementation notes (done, branch `feat/goal-readings`)

- Config: `goal_conflict` in `engine.json` holds `min_drop_pp` = 15 and also `min_se_multiple` = 2 (the "2 SE" of
  §7.2 is a config value too, with the same `_why`). The 15-point rule is inclusive (a drop of exactly 15 points
  counts, with a 1e-9 float tolerance).
- `mc_standard_error` of a goal difference is the sample sd (ddof 1) of the paired indicator difference over
  `sqrt(N)`; it is omitted only for goals without a month in the horizon (those have no difference either).
- Schema: all new result fields are optional in `scenario-result.schema.json` (additive minor, like
  `net_worth_end_mc_se`) but always emitted; `goals[].liquid_at_target`, `median_gap_chf` and
  `month_median_reaches_target` are `null` outside the horizon.
- With `compare_to` set, the baseline is compared too (it gets `delta_vs_reference`, `break_even` and, if it is
  clearly worse on a goal, a conflict line); `delta_vs_baseline` stays `null` for it. Only the reference branch
  itself has `delta_vs_reference`, `break_even`, `comparison_reference` null and no conflict lines. Without
  `compare_to`, `delta_vs_reference` is `null` everywhere and `break_even` is against the baseline.
- `break_even.month` is the first month of the final stretch in which the median paired difference is at least 0
  (the first simulated month if it never is below 0); `null` if the last month is below 0.
- Reference label in sentences: "Nothing changes" for the baseline, else the labels of the branch below the root
  joined by " / ".

### 7.5 Contracts, tests, acceptance

- Result `schema_version` 1.3.0, request 1.1.0 (the engine accepts 1.0.0 and 1.1.0 requests), CHANGELOG entries,
  examples and golden regenerated; guide `02` (request options), `05` (new fields) and `06` (how to show conflict lines
  and the gap) updated.
- Tests: goal extras on a hand-made case with a known answer (constant liquid → exact gap and month); conflict line
  appears for a large drop and not below the threshold or within 2 SE; `compare_to` gives the same numbers as
  `delta_vs_baseline` when `compare_to = baseline`; `break_even` on a constructed case; `balances` subset; unknown
  `compare_to` error; old 1.0.0 request still accepted; full suite and `validate-contracts` pass.
