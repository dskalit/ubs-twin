# 03 — Scenario engine: decision tree + Bayesian Monte Carlo

Read `00-overview.md`, `01-profile.md` §3 and §5, and `02-reference-data.md` §6 first.
Contracts: `contracts/scenario-request.schema.json`, `contracts/event-catalog.json`,
`contracts/scenario-result.schema.json`. Code: `modelling/src/fintwin/engine/` and `.../events/`.

## 1. Purpose

Given a profile and a decision tree of user choices, simulate every branch month by month and return the
distribution of cash, investments, debt and net worth, plus everything plan 04 needs (driver tallies,
expected path with traces, frozen re-runs).

**Bayesian Monte Carlo** means: for every simulated path, first draw the *parameters* (the person's habits
from the profile posteriors, the quality of a future job from the reference salary distribution, the macro
path), then draw the monthly randomness given those parameters. Parameter uncertainty is therefore always
part of the spread; plan 04 separates it from pure randomness.

## 2. Inputs

- `Profile` (plan 01), loaded from the cache by `profile_id`.
- `ScenarioRequest` (contract): `start_month`, `horizon_months`, `n_paths`, `seed`, `options`, `tree`.
  `start_month` must be after `as_of_month` (error `START_BEFORE_PROFILE`). Defaults: `start_month` = profile
  `as_of_month` + 1, `horizon_months` = 120, `n_paths` = 2000,
  `seed` = 0.
- Reference lookups (plan 02 §7) and config `modelling/config/engine.json` (§11).

## 3. Decision tree and branches (`engine/request.py`)

- A node has `id`, `label`, `events` (applied in this branch from their start month) and `children`.
- **Branch** = one root-to-leaf path; its events = all events of the nodes on the path, sorted by start month
  (ties: order of appearance from root to leaf). Branch id = node ids joined by `/`, e.g.
  `root/masters/job_zurich`. A root without children is a single branch.
- **Baseline** = no user events (profile preferences still apply, §7.8). Always simulated, id `baseline`,
  used for deltas. If the tree root has no events and no children, it is equal to the baseline and is
  reported once.
- Later choices are expressed as children: e.g. root → `masters` (start_studies) → children
  `job_zurich` (start_job at month 24) and `abroad` (move + start_job at month 24).
- Validation (HTTP 422 with a message naming the node/event):
  unique node ids and event ids (pattern `^[a-z0-9_-]{1,40}$`); ≤ 16 branches; ≤ 12 events per branch;
  every event start in `[0, horizon_months)`; unknown template; params invalid against
  `event-catalog.json` (type, range, option lists resolved from reference catalogues).
- Warning (not error) `CHILD_STARTS_BEFORE_PARENT` if a child's first event starts before its parent
  node's last event.

## 4. Event templates (`events/`)

Each template implements:

```python
class EventTemplate(Protocol):
    id: str
    def validate(self, params: dict, ctx: CompileContext) -> dict          # normalised params or raise
    def compile(self, event: EventSpec, ctx: CompileContext) -> list[Modifier]
```

`compile` runs **before** simulation and only uses deterministic information (the profile, the request,
reference data and the context left by earlier events of the same branch, e.g. the degree completed by an
earlier `start_studies`). It returns **modifiers** (§5.2). Templates never touch random numbers.

Parameter definitions (ids, types, defaults, option sources) are the contract
`contracts/event-catalog.json`; the descriptions below define the behaviour.

### 4.1 `start_studies` (MVP)

Params: `institution_id`, `level` (`bachelor|master|phd`), `field_id`, `duration_semesters` (default:
`tuition.typical_duration`), `student_origin` (default `resident`), `relocate` (default: true if the
institution's city ≠ current city), `housing_rooms` (default `room_in_shared_flat` when relocating and the
household has 1 adult, otherwise unchanged), `side_income_mode` (`keep_current` default | `fixed` | `none`),
`side_income_monthly_chf` (required if `fixed`).

At start month `s`, end `e = s + 6 · duration_semesters`:
- Employment mode → `student` from `s` to `e`: any active job item ends; job-loss process off.
- Income: `keep_current` keeps the profile `income_main` item; `fixed` replaces it by a fixed item;
  `none` removes it.
- Profile `study_costs` item off; new schedule item `tuition`: `fee_per_semester` at months
  `s, s+6, …` (< e), plus `study_material_monthly` if available (not collected yet: then omitted and listed
  under assumptions as "study materials not included").
- If `relocate`: apply the `move` modifiers (§4.3) to the institution's city at `s` with the domestic
  moving cost.
- At `e`: context `education` = completed `{degree_level, field_id}` where `degree_level` = `<level>_uas`
  for `type = uas`, `<level>_uni` otherwise (`phd` stays `phd`). Employment mode → `not_working`. If the
  branch has no `start_job` at or after `e`, warning `NO_JOB_AFTER_STUDIES` and `income_main`
  (side income) continues.

### 4.2 `start_job` (MVP)

Params: `occupation_id` (catalog id or `graduate`), `city_id` (default current), `relocate`
(default false; if true and the city differs, apply `move` at `s`), `workload_pct` (10–100, default 100),
`known_gross_annual_salary_chf` (optional), `keep_current_income` (default false).

At `s`:
- Ends any active job and, unless `keep_current_income`, the profile `income_main` and `bonus` items.
- Creates item `salary:<event_id>` (§7.2) with a salary distribution:
  - `graduate`: `salaries_graduates` for the context education (`degree_level`, `field_id`); log-salary
    interpolated linearly between `years_after = 1` (at `s`) and `years_after = 5` (at `s + 48`), constant
    after; if `field_id` unresolved → `all` (fallback shown). Degree level = `education.highest_completed` if
    tertiary; otherwise the degree `in_progress` or started by a `start_studies` event earlier in the
    branch (assumed completed by `s`, trace says so); otherwise `all` with warning `DEGREE_ASSUMED`.
    **Regional wage level**: the graduate survey has no geography, so the graduate salary is multiplied by
    `regional_wage_factor(great region of the job city)` = median over all occupations of
    (`salaries_occupations` median in that region ÷ CH median), computed once per request and shown in the
    trace ("wage level in Lake Geneva region vs. Switzerland").
  - occupation: `salaries_occupations` for the job city's great region, the person's age band (re-looked
    up when the age band changes; the table currently has `all` ages only, so the wildcard is used and
    no warning is raised for it). Monthly values include 1/12 of annual bonuses: `G = 12 × monthly`.
  - `known_gross_annual_salary_chf` given → no salary uncertainty; the offer is the actual salary at the chosen
    workload at `s`, so it is not scaled again. Afterwards it follows the job's reference progression (graduate
    1 → 5 years; occupation age bands) at the offer's own position in the reference range: the model draws one
    `z` per job (log G = μ(t) + σ(t)·z), so the offer pins `z* = (ln(offer ÷ workload) − μ(s)) ÷ σ(s)`, clipped to
    ±3, and log G(t) = ln(offer) + μ(t) − μ(s) + (σ(t) − σ(s))·z*. Without reference data the offer stays flat
    (× wage index). This keeps "enter your offer" consistent with value of information, which fixes the same `z`.
  - Workload scales gross linearly.
- Employment mode → `employed`; job-loss process on (§7.5).
- Habit costs rescale by lifestyle (§7.4) using the ratio of the new expected net income to the current
  expected `income_main`.
- Profile `study_costs` off if still on.

### 4.3 `move` (MVP: within Switzerland; P2: `country`)

Params: `city_id` (or `country` in P2), `housing_rooms` (default unchanged), `moving_cost_chf`
(default rule `moving_cost_domestic` / `moving_cost_abroad`), `new_lease` (default true).

At `s`: context city/canton (country) changes; context items are recomputed (§7.3): `rent`,
`health_insurance`, `transport`; tax and the job's great region follow the new canton (for the profile's
current job, `income_main` is scaled per path by `net_pay(G_p, new canton) / net_pay(G_p, old canton)` with
`G_p = gross_from_net(μ_p(income_main))`, shown in the trace); one-off
`moving_cost` at `s`. P2 abroad: habit items × `price_level_index(country) / price_level_index(CH)`,
rent ≈ Swiss rent of the current canton × the same ratio (stated approximation), health insurance from
`abroad.csv`, salary of a job started abroad from `abroad.csv` median net earnings (σ = `default_log_sd`)
unless known, tax via `tax_wedge_average`, FX conversion recorded in the trace.

### 4.4 `one_off` (MVP)

Params: `label`, `amount_chf` (> 0), `direction` (`out` default | `in`). Schedule item at `s`.

### 4.5 `recurring_change` (MVP)

Params: `label`, `target` (a profile category id or `new_item`), `mode` (`percent|amount`), `value`,
`duration_months` (optional, default until the horizon), `direction` (for `new_item`).
`percent` multiplies the target from `s`; `amount` adds a fixed monthly item (price-indexed if
`indexed = true`, default true).

### 4.6 Phase 2 templates

| Template | Params | Behaviour |
|---|---|---|
| `change_workload` | `workload_pct` | active job gross × new/old workload from `s` |
| `career_break` | `duration_months` | job income 0, mode `not_working`, job-loss off; job resumes at the same salary position after |
| `invest_monthly` | `amount_chf`, `risk_tolerance` | replaces the preference saving from `s` |
| `buy_home` | `price_chf`, `city_id`, `property_type`, `rooms`, `down_payment_chf`, `mortgage_product` | affordability and equity checks with `rules.csv` (`mortgage_*`); if the expected path fails → branch `status = infeasible` with reasons (still simulated, flagged); share of paths without enough cash at `s` reported; rent item off; items `mortgage_interest`, `mortgage_amortisation`, `home_maintenance`; balances `home_value` (grows with CPI) and `mortgage` (in debt) |

Implementation rules for the phase 2 templates (agreed 2026-12-03 after implementation):
- `change_workload`: a workload factor (new/old) on the active job's gross from `s`; net pay is recomputed
  through the net-pay functions (tax, social, BVG), so unemployment benefits also use the reduced salary.
  Self-employed income is scaled directly (stated approximation). No active job at `s` → no change, warning
  `NO_ACTIVE_JOB`.
- `career_break`: job items are paused for `duration_months` (same salary item, same per-path draws and
  streams resume afterwards); no job loss and no unemployment-insurance contribution months during the
  break; a `start_job` or `start_studies` during the break ends the paused job. The previous employment mode
  returns only if no later event changed it.
- `invest_monthly`: replaces the preference saving from `s`; its `risk_tolerance` sets the return of the
  whole portfolio from `s` (same `macro/returns` stream for every risk level).
- `buy_home`: at most one per branch (422 otherwise). Own funds count as hard equity and lending value =
  price (MVP), so the 10 % hard-equity check is implied by the 20 % equity check. The branch is
  `infeasible` (still simulated) if equity < 20 %, if affordability cost (imputed 5 % on the mortgage +
  maintenance rule + amortisation to 2/3 of the price over 15 years) > 33 % of the expected-path gross
  income at `s`, or if expected cash at `s` is below the down payment. Checks run after the simulation in
  `run_request`. The down payment is paid from cash without cutting flexible spending; a shortfall is
  financed by the overdraft and the funding gap; the share of paths short of cash is a message, warning
  `DOWN_PAYMENT_CASH_SHORT` above 5 %. The purchase applies the `move` modifiers (moving cost, city and
  rooms, no new-lease premium); rent stops at `s`. Mortgage rate = latest `mortgage_rates.csv` value for the
  product at or before `s`, held constant (assumption listed); linear amortisation; maintenance from the
  rules table on the CPI-indexed home value. Notary/land-register costs and ownership tax effects are not
  included (assumptions listed). `HOME_PRICE_FAR_FROM_REFERENCE` warns when the price per m² (placeholder
  living areas by rooms) is outside [0.5, 2] × the `property_prices.csv` reference.

### 4.7 Phase 3 templates

`have_child` (child costs, allowances, childcare, optional workload change; `family.csv`), `scholarship`
(fixed income item for a duration; `student_support.csv`).

## 5. Compilation: branch → timeline (`engine/timeline.py`)

### 5.1 Context snapshot per month

`compile_branch(profile, branch_events, request) -> Timeline` walks the events in order and produces, for
every month `t`: `context[t]` = `{city_id, canton, great_region, country, household, housing_rooms,
age_years, employment_mode (student|employed|not_working), education, workload_pct}`, and the set of active
**items** with their parameters. This is deterministic and identical for all paths.

### 5.2 Items and modifiers

An **item** is one line of the monthly budget. Kinds:

| Kind | Amount per path and month | Used for |
|---|---|---|
| `profile_stream` | `max(0, μ_p + σ_p · ε_t) × multipliers_t` (μ_p, σ_p drawn per path from the NIG posterior; ε from the category's noise stream) | habit and income streams of the profile |
| `context_stream` | before the first context change: like `profile_stream`; after: `reference(context_t) × factor_p × (1 + ε_t · σ_p/μ_p) × multipliers_t` | rent, health insurance, transport |
| `profile_event` | `occurs_t × size_t × multipliers_t`, occurs with prob `p_p` in eligible calendar months, size log-normal with per-path parameters | bonus, travel, unexpected expense, study costs |
| `salary` | net pay of the job (§7.2), subject to employment state (§7.5) | jobs |
| `schedule` | fixed amounts at given months | tuition, one-offs, moving cost |
| `fixed` | fixed monthly amount (optionally price-indexed) | recurring_change amounts, mortgage items |

A **modifier** is `(op, item_id, from_t, to_t, payload, trace)` with `op` ∈ `add`, `remove`, `scale`,
`replace`, `set_context`. The timeline is the result of applying all modifiers in order. Every modifier
carries a trace segment (plan 04 §7).

## 6. Randomness: named streams (`engine/streams.py`)

- `stream(name) = np.random.default_rng(np.random.SeedSequence(entropy=seed, spawn_key=(zlib.crc32(name.encode()),)))`
- Stream names never contain the branch id, so the same source gets the **same draws in every branch**
  (common random numbers): differences between branches come from the choices, not from luck.
  **Job streams are keyed by job slot** `job<k>` (k-th `start_job` event along the branch, counted from the
  root), not by event id, so sibling branches with alternative jobs share the same salary luck and
  job-loss draws. The profile's current job uses `current`. Other event streams use the event id.
- Parameter streams draw their `(n_paths,)` arrays up front. Monthly streams draw `(n_paths,)` once per
  month in month order (the same numbers as a `(T, n_paths)` array, O(N) memory), whether or not the
  item is active, so adding an event never shifts other draws.

| Stream name | Draws | Source group (plan 04 §3) |
|---|---|---|
| `params/<category>` | NIG (μ, σ) or Beta p + size μ (σ fixed, plan 01 §5) per path | `habits` |
| `factor/<category>` | none (factor = μ_p / reference, derived) | `habits` |
| `noise/<category>` | standard normal `(N, T)` | `shocks` |
| `events/<category>` | uniform `(N, T)` for occurrence, standard normal `(N, T)` for size | `shocks` |
| `salary/job<k>` | standard normal `z_p` `(N,)` | `salary` |
| `jobloss/job<k>`, `jobloss/current` | uniform `(N, T)` hazard, uniform `(N, T)` durations | `shocks` |
| `macro/inflation`, `macro/wage` | normal `(N, years)` | `macro` |
| `macro/returns` | normal `(N, T)` | `macro` |
| `planned/<index>` | normal `(N,)` planned-change multiplier | `habits` |

**Freezing** (needed by plan 04): `simulate(..., freeze={groups})` replaces the draws of a group by their
central values: `habits` → posterior means (μ = μn, σ² = βn/(αn−1), p = mean, size at posterior mean);
`salary` → `z = 0`; `macro` → long-run means every year/month; `shocks` → monthly noise 0, events replaced by
their expectation `p · E[size]` in eligible months, job loss replaced by the expected-unemployment formula
of §7.5. With all four frozen the simulation equals the expected path (§9).

## 7. Monthly model

### 7.1 Indices

Per path: yearly inflation `π_y ~ Normal(mean, sd)` and wage growth `g_y ~ Normal(mean, sd)` from
`macro.csv` `long_run` rows. Monthly price index `P_t = Π_{k≤t} (1 + π_{y(k)})^(1/12)`, wage index `W_t`
likewise, `P_0 = W_0 = 1` at `start_month`. Costs are multiplied by `P_t`, incomes by `W_t`.

### 7.2 Net pay (`engine/netpay.py`)

Per path and job: gross annual `G = exp(μ_ln + σ_ln · z_p) × workload/100 × W_t` (μ_ln, σ_ln from
plan 02 §6.1; interpolation for graduates per §4.2). Then, using `social_contributions.csv` and
`income_tax.csv` for the context canton/household at month `t`:

```
social  = G · rate_ahv_iv_eo + min(G, alv_ceiling) · rate_alv
        + bvg_employee_rate(age) · max(min(G, bvg_upper_limit) − coordination_deduction,
                                       bvg_min_coordinated_salary)          if G ≥ bvg_entry_threshold
        + min(G, nbu_ceiling) · rate_nbu
tax     = G · effective_tax_rate(G / W_tab, canton, household)  (interpolated, plan 02 §5.4)
net_monthly = (G − social − tax) / 12
```

`W_tab` = wage-index growth from the tax table's `period` to month t (plan 02 §6.2): the rate is read at the
income deflated to the table year, because cantons compensate cold progression; this keeps the 2018 ESTV
rates usable for later years (trace shows it). `bvg_employee_rate` is 0 under 25. `gross_from_net(net_monthly, canton, household, age)` inverts this
function numerically (bisection on G ∈ [0, 2,000,000], tolerance CHF 1/year); used for the current job
(§7.5). Salary distributions are uprated to `start_month` by the wage index (plan 02 §6.2) before `W_t`.
Contribution thresholds and ceilings (BVG, ALV, NBU) beyond the last table year grow with the path's wage
index (stated approximation).

Household for tax: `single` if 1 adult; `married_no_children` if 2 adults and no children;
`married_2_children` otherwise (stated approximation). Pension assets from BVG savings are not tracked in
MVP (trace says so).

### 7.3 Context costs and personal factors

When context changes at `s`, for each context item: `base_t = reference(context_t) × factor_p`, where
`factor_p = μ_p / reference(context at as_of)` (plan 01 §6) computed per path from the same posterior draw
μ_p. Reference values are uprated to `start_month` (plan 02 §6.2), then follow `P_t`. Health premiums are
looked up again when a household member changes age group (e.g. turns 26). If the profile factor is `null` (reference missing at as_of): before the change keep the person's own
amount; after the change use `factor = 1` and warning `FACTOR_DEFAULTED`. Rent after a move with
`new_lease = true` is multiplied by `1 + new_lease_premium` (rules table; rules with a `scope` key resolve
canton → CH) until an `asking_rent_monthly`
row exists.

**Partial carry-over of the rent level.** How far above or below typical rent someone lives today says
only partly how they will live after a move or a new flat. After a context change, rent uses
`factor_new = clip(factor_p ^ a, lo, hi)` instead of `factor_p`, with `a` = `context_factor_carryover.rent.exponent`
(0.5) and `[lo, hi]` = `context_factor_carryover.rent.clip` ([0.5, 2]) from `engine.json` (placeholders,
listed as assumptions, `origin = config`). `factor_p` is first clipped by `factor_clip` as before. Before the
first context change nothing changes (the person's own amount). `health_insurance` uses the same rule and
values (`context_factor_carryover.health_insurance`). Other context items keep `a = 1` and no extra clip
unless configured. The trace input is labelled "your rent level, partly carried over" and lists the
exponent as a separate `config` input; the formula template says so.

### 7.4 Habit costs and lifestyle

Habit items are carried into every branch. Multipliers at month `t`:
`P_t × lifestyle_t × location_t × planned_t × flex_t` where
- `lifestyle_t = clip(r, 0.25, 4) ^ (ε_c · preferences.lifestyle_multiplier)` after a job start, with
  `r = (expected net monthly income of the job for this path / W_t) / μ_p(total income)` (deflated to
  `start_month` wages; total income = all income streams + events prorated per month) and `ε_c` from
  `spending_elasticities.csv` (fallback: `modelling/config/engine.json` `default_income_elasticity`, shown as
  placeholder); 1 before any income change. Unemployment does not reduce habits (sticky); flexibility does.
- `location_t` = price-level ratio abroad (P2), else 1.
- `planned_t` = planned-change multiplier (plan 01 §7) from its month.
- `flex_t = 1 − spending_flexibility_pct/100` for `flexible` categories in months where the previous
  month's closing cash < `emergency_buffer_chf`, else 1.
- Every multiplier and cut (lifestyle ratio, flexibility %, credit-limit cut) appears as its own layer in the
  item's trace with its value, so a reduced or zero amount is always explained.

### 7.5 Employment, job loss and unemployment benefits (`engine/employment.py`)

Per path state: `employed`, `unemployed_left` (months), `months_insured` ring buffer of the last
`alv_framework_period_months`, `benefit_months_used`, `last_gross_monthly`.

Each month in employment mode `employed`:
1. If `unemployed_left = 0`: job lost with probability `h` = `monthly_job_loss_hazard` (labour_market,
   canton, age band, falling back to CH) × relative risks `clip(u_canton / u_CH, 0.25, 4)` ×
   `clip(u_ageband / u_CH, 0.25, 4)` from `unemployment_rate` rows (labour_market's own age bands; a risk is
   1 when its row is missing). Relative risks are shown in the trace ("unemployment in Vaud is 1.6× the
   Swiss rate"), so moves and age change job-loss risk. Duration ~ Geometric with mean `D` =
   `mean_unemployment_duration`.
   Eligible for benefits if `sum(months_insured) ≥ alv_min_contribution_months`.
2. If unemployed: income = `replacement × last_gross_monthly × (1 − effective_tax_rate)` while eligible
   and `benefit_months_used < max_benefit_months`, else 0. `max_benefit_months`: age < 25 →
   `alv_max_benefit_months_under_25`; else `sum(months_insured) ≥ alv_contribution_months_standard` →
   `alv_max_benefit_months_standard`, otherwise `alv_max_benefit_months_short` (AVIG Art. 27; the 520-day
   rule for age 55+ is not modelled, stated). Replacement = `with_dependants` rate if the household has children or
   `last_gross_monthly ≤ alv_low_income_threshold_monthly` (AVIG Art. 22 para. 2), else standard.
3. After unemployment, the person returns to the same job salary position (simplification, stated).

**Current job (baseline and every branch until the job ends).** If `context.employment.status` ∈
{`employed`, `part_time`} and `income_main` is active, the process above also runs for the current job
from t = 0 with stream `jobloss/current`: `last_gross_monthly = gross_from_net(μ_p(income_main)) / 12`;
`months_insured` starts full (stated assumption). While unemployed, `income_main` and `bonus` are
replaced by benefits. `self_employed` people are not insured by ALV: no job-loss process (stated);
students' and other incomes (support, side jobs) have none either.

Expected-unemployment formula (frozen `shocks` and expected path): `u_0 = 0`,
`u_{t+1} = u_t (1 − 1/D) + (1 − u_t) h`; expected income = `(1 − u_t) · net + benefit_t`, where
`benefit_t` sums over loss cohorts k ≤ t: inflow `(1 − u_k) h` × survival `(1 − 1/D)^(t−k)` × benefit,
counted only if the cohort was eligible at month k (contribution months at k) and `t − k` < its maximum
benefit months (§7.5). Deterministic, and matches the Monte Carlo mean.

### 7.6 Events and shocks

`profile_event` items occur only in eligible calendar months (profile). Sizes are price-indexed, drawn
with σ fixed at its posterior mean and capped (plan 01 §5). Bonus
(`in`) only while the profile's own `income_main` is active (a new job has no bonus unless a later plan adds
it).

### 7.7 Balances and interest

Order of operations in month `t` (fixed; tests rely on it):

1. Apply the timeline for `t` (items, context).
2. Employment process (§7.5).
3. Income items → `inflow_t`; cost items (incl. flexibility from `cash_{t−1}`) → `outflow_t`; debt
   payments are cost items.
4. `cash = cash + inflow_t − outflow_t`. **Credit limit**: cash never goes below `−credit_limit_chf`
   (engine.json, placeholder, listed under assumptions). If it would, flexible categories are cut first (up to
   100 %), then the remaining gap is recorded as `unfunded_t` (spending that cannot be financed) and cash is
   set to the floor. The floor is `min(−credit_limit_chf, cash_0)`, so an existing overdraft is kept as it is.
   Unfunded spending accumulates in an interest-free `funding_gap` balance (not repaid automatically),
   which is part of `debt` in the result series and therefore of net worth: branches that run out of money
   must not look better. Explanation text: "funding gap, e.g. family support or a study loan".
5. Saving: if `cash > emergency_buffer + saving_amount` move `saving_amount` to investments.
6. Interest: `cash < 0` → `cash · (1 + r_od)^(1/12)` with `r_od` = rule `overdraft_interest_annual`;
   `cash > 0` → savings rate from `macro.csv`. Debts: `principal · (1 + r)^(1/12) − payment_principal_part`.
7. Investments: `· exp(ret_t)`, `ret_t ~ Normal(m/12 − s²/24, s/√12)`, (m, s) =
   `portfolio_return_<risk_tolerance>` long-run mean/sd. Home value (P2): `· P_t / P_{t−1}`.
8. Record balances and tallies.

Accounting identity (tested on every path and month):
`cash_t − cash_{t−1} = inflow_t − outflow_t + unfunded_t − saving_t + interest_t` (`outflow_t` before the
unfunded part is removed).

### 7.8 What the baseline contains

The profile's items as of `as_of_month`, the profile's planned changes, `income_ends_month` (removes
`income_main` from that month), preference saving and flexibility, the current job's job-loss process
(§7.5). No user events.

### 7.9 Ledger mode (validation only)

Internal option `mode = "ledger"` of `simulate_branch` (not in the public request contract), used by the
calibration backtest (plan 06 §6): inflation and wage growth 0, no interest, no investment returns, no
job loss, no saving transfers, no flexibility cuts. Only the profile's streams and events move cash,
like the synthetic ledger.

### 7.10 Warnings from reference data

`RefValue.warnings` (plan 02 §7) of every lookup made while compiling a timeline are collected into the
branch's warning list, de-duplicated and sorted by (code, message) for deterministic output. Lookups happen
per timeline segment, never per month or per path.

## 8. Outputs of one branch run (`engine/simulate.py`)

`simulate_branch(profile, timeline, request, freeze=frozenset()) -> BranchRun` with:
- arrays `(N, T)`: `cash`, `investments`, `debt`, `home_value`, `price_index`;
  derived `liquid = cash + investments`, `net_worth = cash + investments + home_value − debt`;
- per-item monthly mean over paths `(n_items, T)` (for the line-item chart);
- per-path tallies `(N,)`: `months_at_credit_limit`, `unfunded_total_chf`, `months_unemployed`, `job_loss_occurred`, `unexpected_total_chf`,
  `salary_z[job<k>]`, `avg_inflation`, `avg_investment_return`, `months_cash_negative`;
- `status` (`ok|infeasible|error`), `messages`, the resolved event list (start/end months), the timeline's
  trace segments.

## 9. Expected path (`engine/expected.py`)

`expected_path(profile, timeline, request)` = `simulate_branch` with `n_paths = 1` and all groups frozen,
returned as line items per month (amount, direction, class) with their trace segments. It is the
explanation view; it is **not** the median of the Monte Carlo (non-linear rules) and results label it
"expected path".

## 10. Performance

Vectorised over paths, Python loop over months. Targets on a laptop: one branch, 2,000 paths, 120 months
< 0.5 s. Plan-04 analysis runs (one unfrozen reference run plus the frozen re-runs) use
`analysis_n_paths` (default 1,000) with the same seed and compare only with each other; headline
summaries use the full run. Identical runs are computed once (e.g. the salary `z = 0` run equals the
`salary`-frozen run when the branch has one job). Request targets including all re-runs: 3 branches
< 10 s, 9 branches < 25 s. Pre-compute reference lookups per
timeline segment, never inside the month loop.

## 11. Configuration `modelling/config/engine.json`

Further model constants (tax ladder household mapping, status modes, band lists) may live in `engine.json`
when each has a `_why`. `default_n_paths` 2000, `analysis_n_paths` 1000, `max_n_paths` 20000, `max_branches` 16, `max_events_per_branch` 12,
`default_income_elasticity` 0.4 (placeholder, shown as such), `credit_limit_chf` 10000 (placeholder: a
typical account overdraft plus credit card limit; warning `CREDIT_LIMIT_REACHED` when > 5 % of paths reach it), `salary_monthly_cv` 0,
`factor_clip` [0.25, 4], `context_factor_carryover` (per category; `rent` and `health_insurance`: exponent
0.5, clip [0.5, 2], placeholder, §7.3), `lifestyle_ratio_clip` [0.25, 4]. Each entry has a `"_why"` text.

## 12. Module layout

```
engine/
├── request.py      parse + validate request, enumerate branches (§3)
├── timeline.py     compile_branch → Timeline (§5)
├── items.py        item kinds (§5.2)
├── streams.py      named random streams, freezing (§6)
├── netpay.py       §7.2
├── employment.py   §7.5
├── step.py         monthly step (§7.7)
├── simulate.py     simulate_branch (§8)
├── expected.py     §9
└── run.py          run_request(request) → ScenarioResult (calls analysis, plan 04)
events/
├── base.py, registry.py
├── start_studies.py, start_job.py, move.py, one_off.py, recurring_change.py        (MVP)
├── change_workload.py, career_break.py, invest_monthly.py, buy_home.py             (P2)
└── have_child.py, scholarship.py                                                     (P3)
```

## 13. Acceptance criteria and tests

| Test | Checks |
|---|---|
| `test_request.py` | branch enumeration, ids, ordering, every validation error and the warning |
| `test_streams.py` | same seed → identical arrays; different names → independent; adding a branch or event leaves other streams unchanged |
| `test_timeline_<template>.py` | each template's modifiers and context changes on a fixture profile (one file per template) |
| `test_netpay.py` | monotonic in G; thresholds (BVG entry, ALV ceiling, BVG upper limit, rate 0 under 25); interpolation; `gross_from_net(net(G)) ≈ G` |
| `test_employment.py` | eligibility with < and ≥ min contribution; benefit cap; expected-unemployment formula vs. MC mean (200k paths, within 1 %) |
| `test_accounting.py` | identity of §7.7 on every path/month for a 3-branch fixture |
| `test_determinism.py` | full `run_request` twice → identical JSON bytes |
| `test_crn.py` | baseline results identical whether or not other branches are in the request; sibling branches with different `start_job` events share `salary/job1` draws |
| `test_current_job.py` | baseline of an employed profile has job losses at the hazard rate; none for self-employed and students |
| `test_expected_path.py` | all-frozen simulation equals expected path |
| `test_performance.py` (marked slow) | targets of §10 |

## 14. Open questions

1. Should inflation and wage growth be correlated per year? (MVP: independent.)
2. Track pension (BVG) assets as a separate balance in P2?
3. Re-employment after unemployment at a lower salary position?
