# 04 — Analysis and explainability

Read `00-overview.md` and `03-scenario-engine.md` first. Output: the `branches[*]` blocks of
`contracts/scenario-result.schema.json`. Code: `modelling/src/fintwin/analysis/` and `.../explain/`.

## 1. Purpose

Turn `BranchRun`s (plan 03 §8) into what a user can read: ranges of outcomes, goal probabilities, how a
choice compares to doing nothing, which shocks and which uncertainties matter, what extra information would
help, and where every number comes from. The three Bayesian features agreed with the owner:
**(1) confidence that grows with data, (3) uncertainty breakdown by source, (4) value of information.**

## 2. Summary metrics per branch (`analysis/summary.py`, `analysis/goals.py`)

All quantiles use `numpy.percentile(..., method="linear")` over paths. `q` = requested quantiles
(default 5, 25, 50, 75, 95), keys `p5`, `p25`, ….

| Field | Definition |
|---|---|
| `series.<balance>` | quantiles per output step of `cash`, `investments`, `debt`, `net_worth`, `liquid`. Resolution `month`: every month; `year`: months with index `t % 12 == 11` plus the last month. `series.months` lists the `YYYY-MM` of each point |
| `net_worth_end` | quantiles of net worth in the last month (nominal) |
| `net_worth_end_mc_se` | Monte Carlo standard error of each `net_worth_end` quantile, distribution-free from order statistics (no extra runs): for quantile `q` and `N` paths, `j± = N·q ± 1.96·sqrt(N·q·(1−q))` (clipped to [1, N]), `se = (x_(j+) − x_(j−)) / (2 · 1.96)` on the sorted end values |
| `net_worth_end_real` | quantiles of `net_worth_T / price_index_T` (CHF of `start_month`) |
| `p_cash_negative_ever` | share of paths with `cash_t < 0` for some t |
| `p_cash_negative_end` | share with `cash_T < 0` |
| `median_months_cash_negative` | median over paths of the number of months with negative cash |
| `cash_low_p5` | 5th percentile over paths of the path minimum of cash ("bad-case dip") |
| `goals[]` | per profile goal: `probability = P(liquid at target month ≥ target_chf)`, `mc_standard_error = sqrt(p(1−p)/N)`, `in_horizon`; goals after the horizon get `in_horizon = false` and no probability |
| `delta_vs_baseline` | paired comparisons thanks to common random numbers: `net_worth_end_median_difference` = median over paths of `(branch − baseline)` net worth at T; `p_better_than_baseline` = share of paths where the branch's net worth at T is higher; goal probability differences |

Probabilities and the end net-worth quantiles are reported with their Monte Carlo standard error; the
frontend shows a probability with at most whole-percent precision and never claims more precision than
± 2 standard errors. Paired comparisons (`delta_vs_baseline`) use common random numbers; for branches whose
income differs structurally from the baseline this gains little (MC validation: sd of the median difference
CHF 1,000–3,000 at 2,000 paths), so differences are shown with the same rounding as the headline.

## 3. Shock splits and drivers (`analysis/splits.py`)

- `shock_splits[]`: for `job_loss` (paths with `job_loss_occurred`) and `high_unexpected_expenses` (top
  quartile of `unexpected_total_chf`): `share_of_paths`, `net_worth_end_median_with`,
  `net_worth_end_median_without`. Omitted when the share is 0 or 1.
- `worst_decile_drivers[]`: for each per-path tally (plan 03 §8) with non-zero spread that is an input, not
  an outcome (exclude `months_cash_negative`, `months_at_credit_limit`, `unfunded_total_chf`); labels are
  plain language ("how well-paid your first job turns out", never internal slot names):
  mean in the worst 10 % of paths by `net_worth_T` vs. the other 90 %, with unit.

These answer "how do different paths work out depending on different shocks" without extra simulation.

## 4. Uncertainty breakdown — feature 3 (`analysis/breakdown.py`)

Source groups (plan 03 §6): `habits` (what we do not know about the person), `salary` (how good a future
job will be), `macro` (inflation, wage growth, market returns), `shocks` (month-to-month randomness,
unexpected expenses, job loss).

For each branch and metric `Y = net_worth_T`:
1. `Var_full` from the normal run.
2. For each group `g` present in the branch: re-run with `freeze={g}` and the same seed → `Var_g`.
3. `reduction_g = max(Var_full − Var_g, 0)`; `sd_reduction_chf_g = sqrt(Var_full) − sqrt(Var_g)`.
4. `share_g = reduction_g / Σ_g reduction_g` (shares sum to 1 for display);
   `interaction_share = 1 − Σ_g reduction_g / Var_full` reported separately (can be negative; it measures
   how far the sources interact).

**Noise rule (§4 and §5).** Each `sd_reduction_chf` gets a paired-bootstrap standard error (B = 200,
named stream `analysis.bootstrap`, deterministic). A reduction below 2 SE is treated as 0 for shares and
worded "no measurable change"; raw values are never shown as precise when they are noise.

All runs of §4 and §5 use `analysis_n_paths` (plan 03 §10): `Var_full` comes from an unfrozen run of that
size, never from the headline run.

Meaning shown to the user: *"If we knew this source exactly, the spread of your outcome would shrink by
this much."* Cost: up to 4 extra runs per branch.

Plain-language label per group (in `explain/text.py`): `habits` → "what we don't know yet about your
spending and income habits", `salary` → "how well-paid your future job will be", `macro` → "inflation,
wages and markets", `shocks` → "unexpected events and month-to-month ups and downs".

## 5. Value of information — feature 4 (`analysis/voi.py`)

Only actionable information is listed:

1. **`known_salary:<event_id>`** for the first `start_job` event of the branch without a known salary:
   - re-run with that job's `salary/job<k>` stream frozen at `z = 0` → `sd_reduction_chf` (reuses the
     `salary`-frozen run of §4 when the branch has only one job);
   - re-run with `z = −0.674` and `z = +0.674` (25th/75th salary percentile) → for each goal the
     probability range: *"If your salary is at the low end (CHF X), your chance is A %; at the high end
     (CHF Y), B %."*
2. **`more_history_6m`**: re-run with the profile's projected posteriors after 6 more months
   (plan 01 §8) → `sd_reduction_chf` and the projected confidence.

Each item: `id`, `label`, `description`, `metric = net_worth_end`, `sd_reduction_chf`,
`goal_probability_ranges[]` (salary item only). Cost: up to 4 extra runs per branch.

## 6. Confidence — feature 1

`result.confidence` copies the profile's confidence block (plan 01 §8: the share of the 12-month net-flow
uncertainty that is not due to unknown habits) and adds, per branch,
`habits_share` from §4 so the frontend can say *"X % of the uncertainty in this scenario comes from not
knowing your habits well yet; 6 more months of data would narrow it by CHF Y."*

## 7. Explanation traces and citations (`explain/`)

### 7.1 Trace segments

Every item in the expected path (plan 03 §9) has one or more segments (a new segment starts whenever its
formula or inputs change):

```json
{
  "item_id": "rent", "label": "Rent", "class": "context_cost", "direction": "out",
  "from_month": "2027-09", "to_month": "2029-08",
  "formula": "reference rent (Zurich, room in shared flat) × your rent factor × (1 + new-lease premium) × price index",
  "inputs": [
    {"name": "reference rent", "value": 850, "unit": "CHF/month", "origin": "reference",
     "source_id": "…", "fallback_level": "city", "quality": "estimate"},
    {"name": "your rent factor", "value": 0.92, "unit": "ratio", "origin": "profile"},
    {"name": "new-lease premium", "value": 0.1, "unit": "fraction", "origin": "rule", "source_id": "…"}
  ]
}
```

- `class` is the item's class from plan 01 §3.2, or `balance_flow` for savings transfers and interest.
- `origin` ∈ `profile` (learned from the ledger), `reference` (reference table), `user` (questionnaire or
  event parameter), `rule` (rules table), `config` (engine default, e.g. placeholder elasticity).
- Formula strings come from fixed templates in `explain/templates.py`, one per item kind and situation
  (profile stream, context before/after change, salary graduate/occupation/known, net pay, schedule,
  benefit, mortgage, …). No free text generation.

### 7.2 Sources and assumptions

- `result.sources[]`: every `source_id` used in any trace of any branch, with the citation string
  (plan 02 §3.1), `url`, `quality`, `license`.
- `result.assumptions[]`: every input with `quality` ∈ `estimate`, `placeholder`, or `origin = config`
  (whatever the item's origin), plus defaults used instead of an answer (e.g. health deductible) and the
  job-loss hazard (an upper bound: all new SECO registrations),
  with its value and where it is used. The frontend shows these under "assumptions to check".

### 7.3 Text (`explain/text.py`)

Deterministic English sentence templates filled with result numbers (frontend may translate):
- headline per branch: "Median net worth in {end_month}: CHF {p50} (90 % of simulated futures between CHF
  {p5} and CHF {p95})."
- goal lines: "Chance of reaching '{goal}' by {month}: {p} %."
- comparison: "Compared with changing nothing: median difference CHF {d}; better in {share} % of futures."
- conflict line (plan 09 §7.2): "'{goal}' by {month}: chance {p} % on this path vs {q} % on '{reference label}'
  ({d} points lower)." ({d} = difference of the two rounded whole percents; the reference label is the baseline's
  "Nothing changes" or the branch's labels below the root joined by " / ").
- comparison with a chosen branch (plan 09 §7.3): "Compared with '{reference label}': median difference CHF {d};
  better in {share} % of futures."
- uncertainty: "Largest source of uncertainty: {group label} ({share} %)."
- disclaimer (always): "Simulations under stated assumptions, not forecasts or financial advice."
Salary figures in VOI text name their price basis ("CHF of <start_month>"). Probabilities are never
shown as exactly 0 % or 100 % ("<1 %", ">99 %"). Trace segments that apply the price or wage index list
the index inputs (long-run mean with source). Numbers: `CHF 12,300` (thousands separator `,`, rounded to 100 for amounts ≥ 10,000, to 10 otherwise;
the headline net-worth quantiles are rounded to the larger of that step and the largest power of 10 not above
the median's `net_worth_end_mc_se`).
No LLM output is ever placed in the result.

## 8. Module layout

```
analysis/
├── summary.py     §2 series and summary metrics
├── goals.py       §2 goals and deltas
├── splits.py      §3
├── breakdown.py   §4
├── voi.py         §5
├── runs.py        cached analysis re-runs (identical runs computed once)
├── history.py     projected profile after 6 more months (VOI)
└── assemble.py    builds the branch block of ScenarioResult; entry point scenario_result(profile, request)
explain/
├── trace.py       trace segment model + collection from the timeline
├── templates.py   formula templates (defined next to the engine's trace model in engine/trace.py, re-exported)
├── citations.py   sources and assumptions lists
└── text.py        sentence templates
```

## 9. Acceptance criteria and tests

| Test | Checks |
|---|---|
| `test_summary.py` | quantiles, resolution `year` point selection, real values, goal probability and standard error on synthetic arrays |
| `test_deltas.py` | paired differences; baseline vs. itself → 0 and `p_better = 0` |
| `test_breakdown.py` | on a toy model with known additive variances, shares within 2 % of truth |
| `test_voi.py` | frozen salary reduces variance; probability range ordered (low ≤ high) |
| `test_traces.py` | every expected-path item has ≥ 1 segment; every `source_id` in traces is in `result.sources`; placeholders appear in `assumptions` |
| `test_text.py` | templates render with example numbers; formatting rules |

## 10. Open questions

1. Breakdown and value of information on `net_worth_T` only, or also per goal date? (MVP: `net_worth_T`.)
