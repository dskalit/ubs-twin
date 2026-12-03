# 05 — Reading the result

`POST /scenarios/run` returns a `ScenarioResult`
([schema](../scenario-result.schema.json), [full real example](../examples/scenario-result.example.json),
demo person P00001, 60 months, yearly points). The numbers below come from engine runs of that request; a run
on your machine can differ in the last digits, or slightly more after model updates, but the shape is exact.

If you change `options.quantiles` (default `[5, 25, 50, 75, 95]`), the keys of every quantile object change
accordingly (e.g. `[10, 50, 90]` → `p10`, `p50`, `p90`). Keep the default unless you have a reason.

## How to think about the numbers

The backend simulates **2,000 possible futures** per branch: salaries, inflation, market returns, job
losses, unexpected expenses and the person's own habits vary from one future to the next. Results are
therefore **distributions**, reported as quantiles:

- `p50` = median: half of the futures are below, half above;
- `p5` … `p95` = the range that contains 90 % of the futures; `p25` … `p75` contains 50 %.

The **expected path** is something different: one deterministic run with typical values. Use it to
**explain** where the money goes (rent, tax, salary per month, with formulas and sources). Do not present it
as "the most likely future".

## Top level

| Field | Example | Meaning / use |
|---|---|---|
| `schema_version` | `"1.2.0"` | result contract version |
| `request_id`, `profile_id`, `seed`, `n_paths`, `start_month`, `horizon_months`, `output_resolution`, `quantiles` | | echo of the request, with defaults filled in |
| `engine_version`, `reference_data_hash` | `"0.1.0"`, `"0cfa1e39…"` | show in an "about this calculation" footer |
| `disclaimer` | `"Simulations under stated assumptions, not forecasts or financial advice."` | **always show** |
| `confidence` | see below | how well the twin knows the person |
| `baseline_branch_id` | `"baseline"` | id of the "Nothing changes" branch |
| `branches[]` | | one block per branch, **baseline first** |
| `sources[]` | `{source_id, citation, url, quality, license}` | every source cited anywhere in the result |
| `assumptions[]` | `{name, value, unit, quality, origin, source_id, used_in[]}` | values that are estimates, placeholders or defaults: **always show** under "assumptions to check" |
| `warnings[]` | `{code, message, branch_id}` | notes; show `message` near the branch with that `branch_id` |

### `confidence`

```json
{"overall": 0.815, "projected_overall_after_6_more_months": 0.831,
 "net_flow_mean_chf": -1078.62, "net_flow_ci90_chf": [-1225.27, -948.04],
 "habits_share_by_branch": {"baseline": 0.5577, "root/work_now": 0.0, "root/masters/job_zurich": 0.025}}
```

- `overall`: "How well your twin knows your habits: 82 %". Grows with more months of data.
- `habits_share_by_branch[branch_id]`: the share of that branch's uncertainty that comes from not knowing
  the person's habits yet. Example text: "2 % of the uncertainty in this scenario comes from not knowing
  your habits well yet."

## A branch

| Field | Example | Meaning / use |
|---|---|---|
| `branch_id` | `"root/masters/job_zurich"` | node ids joined by `/`; `"baseline"` for "Nothing changes" |
| `label_path` | `["Today", "Master's at UNIL", "Then a job in Zurich"]` | title of the scenario: join with " › ", skipping "Today" |
| `is_baseline` | `false` | |
| `status` | `"ok"` | `ok`; `infeasible` (e.g. a home purchase that breaks Swiss lending rules; still simulated, show the reasons from `messages` prominently); `error` (reserved) |
| `messages[]` | `["0.08% of simulated event sizes were capped at the 99.9th percentile"]` | short notes about this branch |
| `events[]` | `{event_id, template, label, start_month, end_month}` | the choices with real months: draw them as markers on the timeline |
| `series` | see below | balances over time, as quantiles |
| `summary` | see below | end values, risks, goals, comparison with the baseline |
| `shock_splits[]` | see below | "what if I lose my job?" |
| `worst_decile_drivers[]` | see below | what the worst 10 % of futures have in common |
| `expected_path` | see below | monthly money flows with explanations (if requested) |
| `uncertainty_breakdown` | see below | what drives the spread (if requested; `null` otherwise) |
| `value_of_information[]` | see below | which information would reduce the uncertainty (if requested) |
| `text` | see below | ready-made sentences |

### `series`: balances over time (main chart)

```json
"series": {
  "months": ["2027-12", "2028-12", "2029-12", "2030-12", "2031-12"],
  "cash":        {"p5": [...], "p25": [...], "p50": [...], "p75": [...], "p95": [...]},
  "investments": {"p5": [...], ...},
  "debt":        {"p5": [...], ...},
  "net_worth":   {"p5": [...], ...},
  "liquid":      {"p5": [...], ...}
}
```

- With the request option `balances`, only `months` and the chosen keys are present (`months` always is).
- Each array has the same length as `months`. With `output_resolution: "year"` the points are every
  12th month counted from `start_month` (December when the start is January) plus the last month; with `"month"` there is one point per month.
- `cash`: bank account balance (can be **negative**: overdraft down to a credit limit of CHF 10,000).
- `investments`: invested savings. `debt`: loans, mortgage, and the "funding gap" (spending that could not
  be financed even with the overdraft; think "family support or a study loan"). `liquid` = cash +
  investments. `net_worth` = cash + investments + home value − debt.
- **Quantiles are per month, not paths.** The `p50` line connects the medians of each month. It is not
  one simulated future. Draw it as a line with a band (p25–p75 darker, p5–p95 lighter).
- "How does my bank account develop?" = `series.cash`. "How rich will I be?" = `series.net_worth`.

### `summary`: end values and risks (cards)

```json
"summary": {
  "net_worth_end":        {"p5": 30771.36, "p25": 72797.74, "p50": 118891.9, "p75": 173881.37, "p95": 262330.52},
  "net_worth_end_mc_se":  {"p5": 1778.21, "p25": 1653.56, "p50": 1844.18, "p75": 2683.07, "p95": 6869.33},
  "net_worth_end_real":   {"p5": 29549.19, "p50": 115487.57, "...": 0},
  "p_cash_negative_ever": 1.0,
  "p_cash_negative_end": 0.0035,
  "median_months_cash_negative": 7.0,
  "cash_low_p5": -16899.96,
  "goals": [{"goal_id": "G-P00001-01", "name": "Emergency savings", "target_chf": 12800.0, "target_month": "2029-12",
             "in_horizon": true, "probability": 0.945, "mc_standard_error": 0.0051,
             "liquid_at_target": {"p5": 11351.56, "p25": 37659.63, "p50": 64848.45, "p75": 97333.98, "p95": 151500.1},
             "median_gap_chf": -52048.45, "month_median_reaches_target": "2028-02"}],
  "delta_vs_baseline": {"net_worth_end_median_difference": 191638.81, "p_better_than_baseline": 1.0,
                        "goal_probability_differences": [{"goal_id": "G-P00001-01", "difference": 0.945,
                                                          "mc_standard_error": 0.0051}]},
  "delta_vs_reference": null,
  "cash_low": {"month": "2027-01", "median_chf": -14085.4},
  "break_even": {"against": "baseline", "month": "2027-01"}
}
```

| Field | Show as |
|---|---|
| `net_worth_end` | "Net worth at the end (2031-12): typically CHF 119,000; 90 % between CHF 31,000 and CHF 262,000" |
| `net_worth_end_mc_se` | Simulation precision of each quantile. Round the displayed values so you don't show more digits than this (e.g. ± 1,800 → show thousands). The sentences in `text` already do this |
| `net_worth_end_real` | the same in today's money (CHF of `start_month`, inflation removed): "worth CHF 115,000 in today's money" |
| `p_cash_negative_ever` | "Chance your account goes below zero at some point: >99 %" |
| `p_cash_negative_end` | chance the account is below zero at the end |
| `median_months_cash_negative` | "typically 7 months with a negative balance" |
| `cash_low_p5` | "In a bad case (1 in 20) your account dips to CHF −16,900" |
| `goals[]` | one row per goal: name, target, date, `probability` as a whole percent ("95 %"). If `in_horizon` is `false`, the goal date is after the simulation end and `probability` is `null`: show "after the simulated period" |
| `delta_vs_baseline` | `null` for the baseline. Otherwise: "Compared with changing nothing: CHF +191,600 (median difference); better in >99 % of futures"; per goal: change in percentage points. Each goal difference has `mc_standard_error`, the Monte Carlo standard error of that difference (paths are paired); a change smaller than about 2 of them is noise |
| `goals[].liquid_at_target` | quantiles of liquid assets (cash + investments) in the target month, same keys as `net_worth_end`. `null` when `in_horizon` is `false`. Use it to say where the money typically stands at the date: "typically CHF 65,000 (90 % between CHF 11,000 and CHF 152,000)" |
| `goals[].median_gap_chf` | `target_chf` minus the median of `liquid_at_target`. Positive: the typical future is **short** by that amount; negative: it is **above** the target by that amount. `null` outside the horizon |
| `goals[].month_median_reaches_target` | first month in which the median liquid assets are at or above the target (`"2028-02"`), `null` if never within the simulated period or outside it. Say "a typical future is at the target from February 2028", not "you reach the goal" |
| `delta_vs_reference` | only with the request option `compare_to`; `null` otherwise and for the reference branch itself. Same fields as `delta_vs_baseline` (paired paths) plus `reference_branch_id`, and `p_better_than_reference` instead of `p_better_than_baseline`. With `compare_to: "baseline"` the numbers equal `delta_vs_baseline` |
| `cash_low` | `{month, median_chf}`: the month in which the **median** account balance is lowest over the whole horizon, and that median. Always computed on monthly data, also when `series` is yearly. Not the same as `cash_low_p5` (a bad-case path minimum). "Your account is typically at its lowest in March 2027 (CHF −14,100)" |
| `break_even` | `{against, month}`: `against` is the `compare_to` branch if given, else `"baseline"`. `month` is the first month from which the median of the paired net-worth difference (this branch minus `against`) stays at or above 0 until the end; `null` if it is still below 0 at the end. The whole field is `null` for the `against` branch itself. "From March 2029 this choice typically pays off compared with changing nothing" |

### `shock_splits[]` and `worst_decile_drivers[]`: "what could go wrong"

```json
"shock_splits": [
  {"shock": "job_loss", "label": "Job loss", "share_of_paths": 0.1745,
   "net_worth_end_median_with": 35579.65, "net_worth_end_median_without": 49667.46},
  {"shock": "high_unexpected_expenses", "label": "Many unexpected expenses", "share_of_paths": 0.25,
   "net_worth_end_median_with": 40137.01, "net_worth_end_median_without": 48851.88}]
```

"In 17 % of futures you lose your job at some point. Then you typically end with CHF 35,600 instead of
CHF 49,700."

```json
"worst_decile_drivers": [
  {"driver": "months_unemployed", "label": "months without a job", "unit": "months", "worst_10_mean": 1.845, "other_90_mean": 0.501},
  {"driver": "salary_z:job1", "label": "how well-paid your first job turns out (above 0 = better than typical)",
   "unit": "standard deviations", "worst_10_mean": -1.54, "other_90_mean": 0.14}]
```

A small table: "In the worst 10 % of futures … vs. the others". Use `label` and `unit`; ignore `driver`
(an internal id).

### `expected_path`: where does the money go, and where does this come from?

```json
"expected_path": {
  "months": ["2027-12", "2028-12", "2029-12", "2030-12", "2031-12"],
  "balances": {"cash": [...], "net_worth": [...]},
  "line_items": [
    {"item_id": "rent", "label": "Rent", "class": "context_cost", "direction": "out",
     "values": [902.58, 908.1, 1073.52, 1400.78, 1409.34],
     "segments": [
       {"from_month": "2027-01", "to_month": "2029-08",
        "formula": "your own typical monthly amount × price index (your place and housing are unchanged)",
        "inputs": [{"name": "your typical monthly amount (posterior mean)", "value": 900.06, "unit": "CHF/month", "origin": "profile",
                    "source_id": null, "fallback_level": null, "quality": null}, "…"]},
       {"from_month": "2029-09", "to_month": "2031-12",
        "formula": "reference rent for the new context × your rent level, partly carried over (your factor ^ exponent, limited) × (1 + new-lease premium) × price index",
        "inputs": [{"name": "reference rent (zurich, 1, mean)", "value": 1158.21, "unit": "CHF/month", "origin": "reference",
                    "source_id": "fso_rents_by_rooms_cities_2022_2024", "fallback_level": "city", "quality": "official"},
                   {"name": "new-lease premium", "value": 0.2, "unit": "fraction", "origin": "rule",
                    "source_id": "wuest_partner_bilanz_2026", "fallback_level": "exact", "quality": "estimate"}, "…"]}]}
  ]
}
```

- `line_items[].values`: **monthly** amount (CHF per month) at each point of `months`, always positive;
  `direction` says `in` or `out`. Use them for a "monthly budget" view per branch, and to compare
  branches ("rent after the move: CHF 1,401 vs. 903 today").
- `item_id`: stable ids such as `income_main`, `rent`, `health_insurance`, `transport`, `groceries`, …;
  choice-specific items carry the event id: `salary:grad_job_zh`, `tuition:msc_unil`,
  `moving_cost:move_zh`, `benefit:job1` (unemployment benefit); balance flows are `interest`,
  `overdraft_interest`, `unfunded` (funding gap). Use `label` for display.
- `class`: `income`, `context_cost`, `habit_cost`, `shock`, `decision_cost`, `balance_flow`. Group by it
  in a stacked bar ("living costs", "habits", "your choices", …).
- **"Where does this come from?"**: on click, show the segment covering that month: `formula` (plain
  text) and the `inputs` table (`name`, `value`, `unit`). If an input has a `source_id`, show the citation
  from `result.sources[]` with a link to `url` (details: [Sources](#sources-linking-every-number-to-the-original-publication)). Badge by `quality`: `official`, `official_derived`,
  `estimate`, `placeholder`. Badge by `origin`: `profile` = learned from your transactions, `reference` =
  official statistics, `rule` = law or rule, `user` = your answer or choice, `config` = model assumption.
- A new segment starts whenever the formula or its inputs change (e.g. at a move).
- Input `value` can be a number or, rarely, a string (e.g. `"0.5 to 2"`).

### `uncertainty_breakdown`: what drives the spread

```json
{"metric": "net_worth_end", "total_sd_chf": 33134.77, "interaction_share": 0.0224,
 "sources": [
   {"group": "salary", "label": "how well-paid your future job will be", "sd_reduction_chf": 18024.46, "share": 0.8102},
   {"group": "shocks", "label": "unexpected events and month-to-month ups and downs", "sd_reduction_chf": 2531.81, "share": 0.1503},
   {"group": "habits", "label": "what we don't know yet about your spending and income habits", "sd_reduction_chf": 407.21, "share": 0.025},
   {"group": "macro", "label": "inflation, wages and markets", "sd_reduction_chf": 235.41, "share": 0.0145}]}
```

Horizontal bar per source (`share`, sorted as given): "81 % of the uncertainty comes from how well-paid
your future job will be." `sd_reduction_chf`: "If we knew this exactly, the spread would shrink by about
CHF 18,000." A share of 0 means "no measurable effect". `null` if the request had
`include_uncertainty_breakdown: false`.

### `value_of_information[]`: what would help to know

```json
[{"id": "known_salary:grad_job_zh", "label": "Knowing the salary of 'Graduate job in Zurich'",
  "description": "If the gross annual salary of 'Graduate job in Zurich' were known in advance, the spread of net worth in 2031-12 would shrink by about CHF 18,000. Low end (25th percentile): CHF 86,400; high end (75th percentile): CHF 108,000 (gross per year, CHF of 2027-01).",
  "metric": "net_worth_end", "sd_reduction_chf": 18024.46,
  "goal_probability_ranges": [{"goal_id": "G-P00001-01", "low_case_salary_chf": 70828.25, "low_case_probability": 0.966,
                               "high_case_salary_chf": 99261.84, "high_case_probability": 0.997}]},
 {"id": "more_history_6m", "label": "Six more months of transactions", "description": "…", "sd_reduction_chf": 0.0, "goal_probability_ranges": []}]
```

Show as "What would make this clearer" cards: `label` + `description`. For salary items, the goal
ranges can be shown as "If your salary is at the low end (CHF 70,800), your chance is 97 %; at the high
end (CHF 99,300), >99 %." A call to action fits: "Have an offer? Enter the salary" → set
`known_gross_annual_salary_chf` on that `start_job` choice and run again.

### `text`: ready-made sentences

```json
"text": {
  "headline": "Median net worth in 2031-12: CHF 47,000 (90 % of simulated futures between CHF -3,000 and CHF 104,000). In >99 % of simulated futures some spending could not be financed within the credit limit (a funding gap, e.g. family support or a study loan, counted as debt): median CHF 27,800 among those futures.",
  "goal_lines": ["Chance of reaching 'Emergency savings' by 2029-12: <1 %.", "'Career transition' (2032-12) is after the end of this simulation."],
  "conflict_lines": ["'Emergency savings' by 2029-12: chance <1 % on this path vs 96 % on 'Start working now' (96 points lower)."],
  "comparison": "Compared with changing nothing: median difference CHF 118,300; better in >99 % of futures.",
  "comparison_reference": "Compared with 'Start working now': median difference CHF -185,400; better in <1 % of futures.",
  "uncertainty": "Largest source of uncertainty: how well-paid your future job will be (81 %)."
}
```

English, deterministic, with numbers already rounded and probabilities never shown as exactly 0 % or
100 %. Use them as they are (or translate them). `comparison` is `null` for the baseline, and
`uncertainty` is `null` without a breakdown.

- `conflict_lines[]` (always present, often empty): one sentence per goal whose chance on this branch is clearly lower than on the comparison branch (`compare_to` if given, else the baseline). "Clearly" means at least 15 percentage points lower **and** more than 2 standard errors of the paired difference. The baseline gets none (without `compare_to`), and neither does the reference branch. Show them next to the goal lines as a warning that this choice may collide with that goal.
- `comparison_reference` is `null` without `compare_to` and for the reference branch itself.

## Sources: linking every number to the original publication

Every value the model takes from outside the person's own data (a rent, a tax rate, a salary statistic, a
health premium, a legal rule) carries a `source_id`. Each `source_id` resolves to a citation **and a link
to the original publication**, usually the official table or file on the publisher's website (e.g. the
FSO table of average rents by city and number of rooms). The UI can and should show these links next to
the effects of each choice.

### Where the `source_id`s are

| Place in the response | Field | Typical use |
|---|---|---|
| `branches[].expected_path.line_items[].segments[].inputs[]` | `source_id` (or `null` if the input is learned from the person's own transactions, an answer, or a model setting) | "Rent after the move: CHF 1,401/month. Reference rent from the **FSO** ↗" |
| `result.assumptions[]` | `source_id` (or `null` for model placeholders) | "New-lease premium 20 % (estimate, **Wüest Partner** ↗)" |
| `result.sources[]` | the list of **all** sources used anywhere in this result, with `citation`, `url`, `quality`, `license` | a "Sources" section at the bottom of the result page |
| `profile.categories[].personal_factor.reference.source_id` | in the profile | "You pay 0.97× the typical rent (**FSO** ↗)" |

### From a number to the link (3 steps)

1. The user clicks an amount, e.g. the rent of the branch "Master's at UNIL › Then a job in Zurich" in 2030.
2. Find the line item (`item_id: "rent"`) and the **segment** whose `from_month` … `to_month` contains that
   month. Show its `formula` and its `inputs`.
3. For each input with a `source_id`, look it up in `result.sources[]` (build a map `source_id → source`
   once per result) and show the source as a link:

```ts
const sourcesById = new Map(result.sources.map((s: any) => [s.source_id, s]));

function sourceLink(input: { source_id: string | null }) {
  if (!input.source_id) return null;               // learned from the person's data, an answer, or a model setting
  const s = sourcesById.get(input.source_id);
  return s ? { text: s.citation, href: s.url, quality: s.quality } : null;
}
```

Real example (from the result in `contracts/examples/`):

```json
{"source_id": "fso_rents_by_rooms_cities_2022_2024",
 "citation": "Swiss Federal Statistical Office (FSO/BFS) — Average rent in francs by number of rooms for the 10 largest cities, 2022-2024 pooled (je-d-09.03.03.42_2022-2024) — 10 largest Swiss cities — 2022-2024 (pooled) — Retrieved 2026-12-03 — https://www.bfs.admin.ch/asset/de/je-d-09.03.03.42_2022-2024",
 "url": "https://www.bfs.admin.ch/asset/de/je-d-09.03.03.42_2022-2024",
 "quality": "official",
 "license": "FSO terms of use OPEN-BY: open use, source must be provided"}
```

For a details panel ("about this source"), `GET /sources/{source_id}` also returns the provider, dataset
title and code, geography, reference period, retrieval date and the required `attribution` text
([02](02-api-reference.md#10-get-sourcessource_id)).

### Where to find it in the source: `source_note`

The link leads to the publisher's page or file. To let the user find the **exact figure** in that file,
every trace input with `origin` `reference` or `rule`, and every `assumptions[]` item with a `source_id`,
also has `source_note` (string or `null`, at most 400 characters, schema `1.2.0`). It is the locator of the
row the number comes from: which file, sheet, column and row. Show it under the link, as a small grey line
"where to find it in the source". It is `null` for inputs without a reference row (`profile`, `user`,
`config`), so test for it:

```ts
function sourceBlock(input: { source_id: string | null; source_note?: string | null }) {
  const link = sourceLink(input);
  if (!link) return null;
  return { ...link, whereToFind: input.source_note ?? null };   // <a href=url>citation</a> + small text
}
```

Real example (graduate salary of the example request, 1 year after graduation):

```json
{"name": "published 25th percentile (graduate salary, 1 year after graduation)", "value": 80000.0,
 "unit": "CHF/year", "origin": "reference", "source_id": "fso_graduate_earnings_1y_2025",
 "fallback_level": "exact", "quality": "official",
 "source_note": "FSO EHA su-d-15.11.03.17 sheet TA3E61-2: UH Master, FSO field 'Wirtschaftswissenschaften', work place Switzerland, column '1. Quartil'; CV 1.3%; cohort 2024 surveyed 2025; standardised to full time"}
```

Display: "FSO graduate survey ↗" (link from `sources[]`), then under it "Where to find it in the source: FSO EHA
su-d-15.11.03.17 sheet TA3E61-2: UH Master, FSO field 'Wirtschaftswissenschaften', work place Switzerland,
column '1. Quartil' …". Notes are text for people (English, with the official German sheet and column names
in quotes): show them as they are, do not parse them. A long note can be collapsed after the first sentence.
Interpolated values (for example an effective tax rate between two income steps) join the notes of the two
rows they lie between with " | ".

### Showing salary expectations

Salary traces list the **published** figures as separate inputs, next to the inputs the simulation uses.
For a graduate job (`salary:<event id>`, formula "net pay of a graduate job …") there are three inputs for
1 year and three for 5 years after graduation; for an occupation job three inputs of monthly salary:

| `name` starts with | Meaning |
|---|---|
| `published 25th percentile (…)` | 25 % of people earn less than this |
| `published median (…)` | half earn less, half more |
| `published 75th percentile (…)` | 25 % earn more than this |

They are the numbers exactly as printed in the publication (gross, full-time equivalent, `unit`
`CHF/year` for graduates and `CHF/month` for occupations, reference year in `source_note`). They are **not**
scaled to the start month: the input "graduate salary, … median" next to them is the same median moved to the
start month with the wage index, and it is the one the simulation uses (so it can be a little higher than the
published median). Show the published figures to explain the salary, and the model figure when you show the
path. Do not recompute net pay from them.

Suggested wording (find the inputs by name prefix and the part in brackets):

> Official figure: median CHF 90,000; 25 % of graduates earn less than CHF 80,000, 25 % more than CHF 100,000
> (FSO graduate survey, sheet TA3E61-2, 1 year after graduation) ↗

```ts
const pub = (seg: any, stat: string, what: string) =>
  seg.inputs.find((i: any) => i.name.startsWith(`published ${stat} (${what}`));

const p25 = pub(seg, "25th percentile", "graduate salary, 1 year");
const med = pub(seg, "median", "graduate salary, 1 year");
const p75 = pub(seg, "75th percentile", "graduate salary, 1 year");
if (p25 && med && p75) {
  text = `Official figure: median CHF ${fmt(med.value)}; 25 % of graduates earn less than CHF ${fmt(p25.value)}, ` +
         `25 % more than CHF ${fmt(p75.value)} (${sourceLink(med).text}, ${sheetOf(med.source_note)}) ↗`;
}
```

If a table has no quartiles for a row, only `published median (…)` is listed, together with an input
`published quartiles (…)` whose `value` is the text `"not in the table"`: then show the median alone and do
not invent a range. (Today every graduate and occupation row has quartiles; the rule protects later tables.)
The quartiles describe all people in that group (degree and field, or occupation), not the user: call them
the "published range", not "the range of your future salary".

### Rules for showing sources

- **Link to `url`**, opening in a new tab. These are the publishers' own pages and files. The backend
  does not host copies: several licences allow citing the figures, but not redistributing the files.
- **Show the `citation` text** (or at least provider + dataset title) next to the link. Some licences
  require the source to be named (FSO: "source must be provided"); `GET /sources/{id}` → `attribution`
  gives the exact wording.
- **Show `quality` as a badge**: `official` (published by an authority), `official_derived` (computed by us
  from official data, e.g. converted to monthly), `estimate` (non-official or approximate source),
  `placeholder` (a model assumption without a source; the only source without a `url`). In `assumptions[]`, `quality` can
  also be `config` (a model setting).
- **Inputs without a `source_id`** need a label too: `origin: "profile"` → "learned from your
  transactions", `"user"` → "your answer or choice", `"config"` → "model assumption" (listed under
  assumptions).
- **`fallback_level`** on an input tells how specific the statistic is: `exact`, `city`, `canton`, `region`,
  `country`, `wildcard`. Anything broader than what the user picked (e.g. `country` for a rent in a small
  town) deserves a hint such as "Swiss average used, no figure for this city".

## Branch comparison view (recommended)

| Row | Source |
|---|---|
| Scenario | `label_path` |
| Net worth at the end (typical, 90 % range) | `summary.net_worth_end.p50`, `p5`–`p95` |
| vs. nothing changes | `summary.delta_vs_baseline.net_worth_end_median_difference`, `p_better_than_baseline` |
| Goal X | `summary.goals[i].probability` |
| Risk of a negative account | `summary.p_cash_negative_ever` |
| Rent / salary per month after the choice | `expected_path.line_items` (`rent`, `salary:*`) at the last point |
| Main uncertainty | `uncertainty_breakdown.sources[0]` |
| Status | `status` (+ `messages`) |
