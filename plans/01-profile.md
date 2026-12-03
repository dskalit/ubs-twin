# 01 — Profile: transactions + questionnaire → personal profile

Read `00-overview.md` first. Output contract: `contracts/profile.schema.json`
(example: `contracts/examples/profile.example.json`). Code: `modelling/src/fintwin/profile/`.

## 1. Purpose

Turn a user's history and answers into a **profile**: what the twin believes about the person at
`as_of_month`, as Bayesian posteriors, plus their current balances, context, goals and preferences.
The profile is the only thing the engine knows about the person. It must work for **any** user:
nothing in this module may reference a specific profile id, city or persona.

## 2. Inputs

### 2.1 Dataset mode (synthetic users in `Data/`)

Given a `profile_id`, read (all read-only):

| File | Used for |
|---|---|
| `Data/synthetic-profiles.csv` | age, city, canton, household type, employment status, opening cash |
| `Data/synthetic-transactions.csv` | ledger (all rows of that profile) |
| `Data/synthetic-cash-balances.csv` | closing cash of `as_of_month` (preferred source for current cash) |
| `Data/synthetic-accounts.csv` | opening balance (fallback for current cash) |
| `Data/synthetic-assets.csv` | investments = sum of `value_chf` where `asset_type != cash` |
| `Data/synthetic-liabilities.csv` | debts (principal, annual rate, monthly payment) |
| `Data/synthetic-goals.csv` | goals (pre-fill of questionnaire section C) |

Questionnaire answers are optional in dataset mode. Missing answers take values from the files above or
the defaults in `contracts/questionnaire.json`.

**Reference date `as_of_date`.** No rule ever reads the system clock (determinism). Dataset mode:
`as_of_date` = the latest transaction date in the whole `Data/synthetic-transactions.csv` (the same for
every profile). Upload mode: optional input `as_of_date` (`YYYY-MM-DD`), default = the latest transaction
date of the upload. `build_profile` accepts an explicit override (§9).

### 2.2 Upload mode (any new user)

- Transactions: CSV or JSON rows with required fields `date` (YYYY-MM-DD), `amount_chf` (signed),
  `category` (ledger category), optional `transaction_id`, `description`, `transaction_type`, `currency`.
- Questionnaire answers (`contracts/questionnaire-answers.schema.json`), validated against the schema.
- Current cash comes from the answer `money.cash_today_chf` (required in upload mode).

Out of scope for now: automatic categorisation of raw bank descriptions. Uploaded rows must carry a ledger
category; unknown categories are handled by §3.2.

## 3. Ingest, validate, categorise (`ingest.py`, `categorise.py`)

### 3.1 Validation rules (reject = raise `ProfileInputError`; warn = add to `warnings`)

| Rule | Action | Warning code |
|---|---|---|
| Missing required column | reject | — |
| `currency` present and ≠ `CHF` | reject (multi-currency is out of scope) | — |
| Unparseable date or amount | drop row | `ROWS_DROPPED_INVALID` |
| Duplicate `transaction_id` | keep first | `DUPLICATE_TRANSACTIONS` |
| Amount = 0 | drop row | `ROWS_DROPPED_INVALID` |
| Sign contradicts `transaction_type` (income < 0 or expense > 0) | keep, use the sign of the amount | `SIGN_MISMATCH` |
| Date after `as_of_date` (§2.1; never the system clock) | drop row | `FUTURE_TRANSACTIONS` |

### 3.2 Category map

Ledger category names are normalised before the lookup (lower case, spaces and `-` → `_`, trimmed), so
`Groceries` and `housing rent` match `groceries` and `housing_rent`.

`modelling/config/category_map.csv` (created in M2, content exactly as below; extend only by plan change):

| ledger_category | model_category | class | model | direction | flexible | reference_table |
|---|---|---|---|---|---|---|
| salary_or_support | income_main | income | stream | in | false | |
| annual_bonus | bonus | income | event | in | false | |
| housing_rent | rent | context_cost | stream | out | false | rents |
| health_insurance | health_insurance | context_cost | stream | out | false | health_insurance |
| transport | transport | context_cost | stream | out | false | transport |
| telecom | telecom | habit_cost | stream | out | false | |
| utilities | utilities | habit_cost | stream | out | false | |
| groceries | groceries | habit_cost | stream | out | false | |
| pharmacy | pharmacy | habit_cost | stream | out | false | |
| restaurants | restaurants | habit_cost | stream | out | true | |
| retail | retail | habit_cost | stream | out | true | |
| leisure | leisure | habit_cost | stream | out | true | |
| travel | travel | habit_cost | event | out | true | |
| unexpected_expense | unexpected_expense | shock | event | out | false | |
| education | study_costs | decision_cost | event | out | false | |

Meaning of the columns:

- **class** — how scenarios treat the category:
  `income` (replaced by job/study events), `habit_cost` (personal habit, carried into every future,
  scaled by income elasticity and price level), `context_cost` (depends on where/how the person lives:
  recomputed as reference × personal factor when context changes), `decision_cost` (exists because of a
  decision, e.g. current study fees; switched off/replaced by events), `shock` (involuntary).
- **model** — statistical model: `stream` (a value every month) or `event` (occurs in some months).
- **flexible** — can be cut when cash is low (plan 03 §7.4, `flex_t`).
- Unknown ledger categories: outflows → `other_expense`, inflows → `other_income`. If the category has a
  non-zero total in ≥ 75 % of complete months → `stream`, otherwise `event`; class `habit_cost` for
  outflows and `income` for inflows; warning `UNKNOWN_CATEGORY`.

### 3.3 Monthly aggregation (`monthly.py`)

1. Sum amounts per `(month, model_category)`; store absolute values (direction comes from the map).
2. **Complete months**: drop the first month if the earliest transaction day > 7, drop the last month if
   the latest transaction day < 24 (partial months distort means). Record dropped months.
3. Months inside the range with no rows for a stream category count as 0 (they are observations). This
   also holds for a mapped stream category that never appears in the ledger: n zero observations, so a
   person without rent is learned as ≈ 0 rent, never given a peer rent (info warning `CATEGORY_NOT_OBSERVED`).
4. `as_of_month` = last complete month. History length `n` = number of complete months.
5. If `n < 3`: warning `INSUFFICIENT_HISTORY` (profile still built; priors dominate). If `n = 0`: the
   profile is prior-only; questionnaire answers `money.monthly_net_income_chf` and `money.monthly_rent_chf`
   are each used as a single observation of `income_main` and `rent`.

## 4. Peer priors — empirical Bayes (`priors.py`)

Priors come from **peers**: synthetic profiles with the same employment status and age band.
They are pre-computed once by `python -m fintwin.profile.build_peer_priors`, which writes
`modelling/config/peer_priors.json` (committed; rebuild whenever `Data/` or the category map changes).

### 4.1 Peer groups

- Age bands: `18-25`, `26-35`, `36-50`, `51-65`, `66+`. Age = `context.age` at `as_of_month` (§7).
- Statuses with < 30 profiles per cell in `Data/` (e.g. `student`, `unemployed`) always use the
  `employment_status|*` level. That is expected and not a warning.
- Cell key: `employment_status|age_band`. A cell needs ≥ 30 profiles; otherwise fall back to
  `employment_status|*`, then `*|*`. The profile records the key used and the fallback level.
- Employment statuses from the questionnaire that do not exist in `Data/` (e.g. `apprentice`) map to the
  nearest status in `modelling/config/status_fallback.json` (`apprentice → student`).

### 4.2 Stream prior: Normal-Inverse-Gamma on the monthly CHF amount

For each stream category and peer group, using peers with ≥ 6 complete months:

- `m_i` = peer i's mean monthly amount, `v_i` = sample variance (ddof = 1), `n_i` = months.
- `μ0 = median(m_i)`
- `within = median(v_i)`
- `between = max(var(m_i, ddof=1) − mean(v_i / n_i), (0.01 · max(μ0, 1))²)`
- `κ0 = clip(within / between, 1e-3, 5)` — this is the hierarchical-model weight: the prior counts as κ0
  months of data, so people who differ a lot from each other are learned mostly from their own data.
- `α0 = prior_alpha0` (config `modelling/config/priors.json`, default 3), `β0 = within · (α0 − 1)` so the
  prior mean of σ² equals the typical within-person variance.
- Peers with a zero total in the category are **included** (zeros are real behaviour). `within` is floored at
  `min_within_variance_chf2` (`priors.json`) so κ0 stays finite for near-constant categories.
- If fewer than 10 peers have the category: use the `*|*` group for that category.

### 4.3 Event priors

- **Eligible calendar months (seasonality)**, computed on the whole population per category: share of all
  occurrences by calendar month; if the 3 largest shares sum to ≥ 0.8, eligible months = months with
  share ≥ 0.05; otherwise all 12 months. (In `Data/` this yields `bonus → [12]`, `study_costs → [2, 9]`,
  `travel → [2, 8]`.) Per person, the eligible months are this population set **plus** the calendar months in
  which the person had occurrences, so own behaviour is never discarded.
- **Occurrence**: an eligible month is an occurrence if the category total > 0. Pooled peer rate `r`.
  Prior `Beta(a0, b0)` with `a0 = r · s + 0.5`, `b0 = (1 − r) · s + 0.5`, `s = event_prior_strength`
  (config, default 12 pseudo-months).
- **Size**: `z = ln(total in occurrence month)`. Prior NIG with `μ0 = mean(z)`, `κ0 = 2`, `α0 = 3`,
  `β0 = var(z) · 2`, from peers; if peers have < 10 occurrences use the whole population.

## 5. Posteriors (`posterior.py`)

Implement two immutable classes with exactly these update rules.

**NIG** `(μ, κ, α, β)`, data `x_1..x_n`, mean `x̄`, `SS = Σ(x − x̄)²`:

```
κn = κ + n
μn = (κ μ + n x̄) / κn
αn = α + n / 2
βn = β + SS / 2 + κ n (x̄ − μ)² / (2 κn)
```

- Sampling one parameter set: `σ² = βn / Gamma(αn, 1)`, `μ ~ Normal(μn, σ² / κn)`.
- Summary for the profile: `mean_chf = μn`; 90 % credible interval of μ = `μn ± t(0.95, 2αn) ·
  sqrt(βn / (αn κn))`; `noise_sd_chf = sqrt(βn / (αn − 1))`; `prior_weight = κ / κn`.

**Beta-Bernoulli** `(a, b)`, `k` occurrences in `n` eligible months: `a + k`, `b + n − k`.
Summary: probability `a / (a + b)`, 90 % interval from the Beta quantiles.

Event size posterior is an NIG on `z = ln(size)`; summary `median_chf = exp(μn)`,
`mean_chf = exp(μn + βn / (2 (αn − 1)))`.

**Sampling event sizes (tail control).** Drawing σ² from the Inverse-Gamma makes `E[exp z]` infinite: the
audit found single simulated bonuses of several million CHF. For **event sizes only**, σ² is fixed at its
posterior mean `σ̄² = βn / (αn − 1)` and only μ is drawn, `μ ~ Normal(μn, σ̄² / κn)`; every simulated
size is capped at `exp(μn + size_cap_z · σ̄ · sqrt(1 + 1/κn))` with `size_cap_z` in `priors.json`
(default 3.09 = 99.9th percentile). The share of capped draws is reported in the run messages.
Streams keep full NIG sampling (Student-t tails, finite variance).

All categories in the category map get a posterior, also if the person has no data for them
(then posterior = prior, `months_observed = 0`).

## 6. Personal factors (`factors.py`)

For each `context_cost` category, the personal factor links the person's own level to the reference value
of their current context (plan 02). The engine uses it when the context changes (plan 03 §7.3).

| Category | Reference lookup (plan 02 table) | Context keys |
|---|---|---|
| rent | `rents`, stat preference `median`, then `mean` (statistic used shown in the trace) | city (→ canton → CH fallback), `housing.rooms` answer |
| health_insurance | `health_insurance`, stat `mean` | canton, premium region, each household member's age group, deductible (no question yet: `profile_defaults.json` `health_deductible_chf`, adults and young adults 300, children 0, listed as an assumption); sum over members |
| transport | `transport`, stat `value` | city, pass type `local_monthly` |

- `factor_s = μ_s / reference_value` for posterior draws `μ_s` (S = 4,000 draws, stream `profile.factors`)
  → store mean and 90 % interval.
- Reference values are first uprated from their `period` to `as_of_month` (plan 02 §6.2).
- Clamp to `[0.25, 4]`; if clamped: warning `FACTOR_CLAMPED`.
- `RefValue.warnings` are copied into the profile's `warnings` (de-duplicated, sorted by code then message).
- If the reference value cannot be resolved (table not yet collected, e.g. `transport` is phase 2):
  `personal_factor = null`, warning `REFERENCE_MISSING`. The engine then keeps the person's own amount while context is unchanged and uses
  reference × 1.0 after a context change (plan 03 §7.3).
- The synthetic ledger is not calibrated to real Swiss prices, so factors for synthetic users may be far
  from 1. That is expected and shown, not corrected. After a context change the engine carries the rent and health-insurance factors over only partly
  (plan 03 §7.3); the stored factor itself is unchanged.

## 7. Questionnaire (`questionnaire.py`)

The question set is the contract `contracts/questionnaire.json`; answers follow
`contracts/questionnaire-answers.schema.json`. Mapping of answers to the profile:

| Question id | Profile field | Rule |
|---|---|---|
| `about.age` | `context.age` | dataset mode default: `age_at_start` + whole years between `as_of_date` and `as_of_month` |
| `about.canton`, `about.city` | `context.canton`, `context.city` | city must exist in `reference-data/tables/geo.csv`; else keep canton only, warning `CITY_UNKNOWN` |
| `about.household_adults`, `about.household_children` | `context.household` | dataset default from `household_type`: single → 1/0, couple → 2/0, family → 2/2, shared_housing → 1/0 |
| `about.housing_rooms` | `context.housing_rooms` | default: single → `1`, shared_housing → `room_in_shared_flat`, couple → `2`, family → `4` |
| `about.employment_status`, `about.workload_pct`, `about.occupation_id` | `context.employment` | dataset default from profile; workload default 100 for employed and self_employed, 50 part_time, 0 otherwise |
| `about.education_completed`, `about.education_in_progress`, `about.education_field` | `context.education.highest_completed`, `.in_progress` (`none` → null), `.field_id` | dataset default: students → completed `matura`, in progress `bachelor_uni`; others → `unknown`, null |
| `money.cash_today_chf` | `state.cash_chf` | required in upload mode; dataset mode: closing cash of `as_of_month` |
| `money.investments_chf` | `state.investments_chf` | dataset default: assets |
| `money.debts` | `state.debts` | dataset default: liabilities |
| `money.income_ends_month` | `preferences.income_ends_month` | the baseline stops `income_main` from this month (e.g. end of family support) |
| `money.monthly_net_income_chf`, `money.monthly_rent_chf` | observations | only used when `n = 0` (§3.3) |
| `goals.list` | `goals` | dataset default: `synthetic-goals.csv`; `target_month` = month of `target_date`; `type` from `goal_name` via `profile_defaults.json` `goal_type_map`: Emergency savings → `emergency_fund`, Housing deposit → `home_deposit`, Education flexibility → `education`, Retirement reserve → `retirement`, Career transition → `other`, Long-term financial resilience → `other`; unknown names → `other` |
| `habits.lifestyle_when_income_rises` | `preferences.lifestyle_multiplier` | `keep_same → 0`, `moderate → 1`, `follow_income → 1.5` (multiplies reference elasticities, plan 03 §7.4) |
| `habits.spending_flexibility_pct` | `preferences.spending_flexibility_pct` | 0, 10, 20, 30 |
| `habits.emergency_buffer_chf` | `preferences.emergency_buffer_chf` | default 0 |
| `habits.planned_changes` | `preferences.planned_changes` | list of `{category, change_pct, from_month, confidence}` |
| `habits.monthly_saving_chf` | `preferences.monthly_saving_chf` | default 0; moved from cash to investments monthly if cash > buffer |
| `habits.risk_tolerance` | `preferences.risk_tolerance` | `low/medium/high` → portfolio row in `macro` table (plan 02) |

**Planned changes as evidence.** A planned change does not alter the posterior (it is about the future,
the posterior is about habits). The engine applies it to every branch from `from_month` as a multiplier
`1 + change_pct/100` with per-path uncertainty `Normal(1 + change_pct/100, sd)`, `sd` = 0.05 / 0.15 / 0.30
for confidence high / medium / low (config `priors.json`). The trace cites "your answer".

## 8. Confidence (`confidence.py`) — user-facing feature 1

Quantity: the **net flow over the next 12 months** under current habits, `F = Σ_{m=1..12} (in_m − out_m)`
(no scenario, no macro). By the law of total variance over the parameters θ:
`Var(F) = Var_θ(E[F | θ])` (**epistemic**: what we do not know yet about the person's habits)
`+ E_θ[Var(F | θ)]` (**aleatory**: month-to-month randomness and events that remain even with perfect
knowledge).

1. Draw S = 4,000 parameter sets θ_s from the posterior (stream `profile.confidence`, same sampling rules
   as §5). Given θ, categories and months are independent: `E[F|θ_s] = Σ_m Σ_c sign_c · E[x_cm | θ_s]`,
   `Var(F|θ_s) = Σ_m Σ_c Var(x_cm | θ_s)`; streams use μ, σ²; events in eligible months use
   `p · E[size]` and `p · E[size²] − (p · E[size])²`.
2. `epistemic = var_s(E[F|θ_s])`, `aleatory = mean_s(Var(F|θ_s))`,
   `confidence.overall = aleatory / (aleatory + epistemic)` ∈ (0, 1]: the share of the remaining
   uncertainty that more data about the person could **not** remove. For a stream with a weak prior this
   is ≈ n / (n + 12) (3 months → 0.20, 12 → 0.50, 24 → 0.67), so it grows visibly with data.
   `by_category`: the same ratio per category.
3. `net_flow_mean_chf`, `net_flow_ci90_chf`: monthly, from the posterior draws of `E[F|θ] / 12`.
4. **Projection after 6 more months** (used for value of information, plan 04 §5): update each NIG with 6
   pseudo-observations at its posterior mean (`κ + 6`, `α + 3`, `β + 3 · β / (α − 1)`) and each Beta with
   `6 · share_eligible` months at its mean rate; recompute → `projected_overall_after_6_more_months`.
   This is the expected posterior uncertainty, an approximation stated in the trace.

**Seed.** Profile draws (`profile.factors`, `profile.confidence`) use the named-stream construction of
plan 03 §6 with the fixed seed `profile_seed` from `priors.json` (default 0): a profile is deterministic.

## 9. Output and module layout

`build_profile(inputs, *, as_of_date=None, history_end_month=None, peer_priors=None) -> Profile` in
`builder.py`. `as_of_date` overrides §2.1; `history_end_month` (`YYYY-MM`) drops every transaction after
that month before anything else; `peer_priors` replaces `config/peer_priors.json`. The last two exist for
the calibration backtest (plan 06 §6). `build_peer_priors(profile_ids=None, history_end_month=None,
exclude=()) -> PeerPriors` is the function behind the CLI of §4 (CLI: all profiles, all months).
Defaults that are not priors (`health_deductible_chf`, `goal_type_map`) live in
`modelling/config/profile_defaults.json`. It orchestrates:
ingest → categorise → monthly → peer group → posteriors → factors → questionnaire mapping → confidence →
validate against `profile.schema.json` (fail loudly in tests, warn in production).

```
modelling/src/fintwin/profile/
├── models.py        pydantic models mirroring profile.schema.json
├── ingest.py        dataset + upload readers, validation rules §3.1
├── categorise.py    category map §3.2
├── monthly.py       aggregation, complete months §3.3
├── priors.py        peer groups, prior construction, build_peer_priors CLI §4
├── posterior.py     NIG, BetaBernoulli §5
├── factors.py       personal factors §6
├── questionnaire.py answers → profile §7
├── confidence.py    §8
└── builder.py       build_profile()
```

Shared helpers: `fintwin/rng.py` holds `named_stream(seed, name)` (plan 03 §6 construction), used by the
profile and re-exported by `engine/streams.py`. Additional warning codes: `CATEGORY_NOT_OBSERVED`,
`ASSUMPTION` (stated modelling assumption, e.g. other adults' age group). Mapping tables of §7 (lifestyle
multiplier, workload defaults, household defaults) live in `profile_defaults.json`.

Profiles are cached as JSON under `modelling/.cache/profiles/<profile_id>.json` (git-ignored).

## 10. Acceptance criteria and tests

| Test (`modelling/tests/`) | Checks |
|---|---|
| `test_posterior.py` | NIG and Beta updates match hand-computed values; sampling mean/variance match analytic values within 2 % for 200k draws |
| `test_priors.py` | κ0 formula on a constructed population; fallback order of peer groups; seasonality detection gives `[12]` and `[2, 9]` on `Data/` |
| `test_monthly.py` | complete-month trimming; zero months counted; dropped months reported |
| `test_ingest.py` | every rule of §3.1; results do not depend on the system clock (explicit `as_of_date`) |
| `test_confidence.py` | one weak-prior stream gives ≈ n/(n+12); confidence rises with n; projection > current; event-size cap applied |
| `test_factors.py` | factor = μ / reference; clamping; missing reference → null + warning |
| `test_questionnaire.py` | every mapping row of §7, including dataset-mode defaults |
| `test_profile_generality.py` | builds all 1,200 synthetic profiles: no exception, no NaN/inf, every profile validates against the schema; runtime < 60 s total |
| `test_profile_example.py` | the built profile of P00001 has the same structure as `contracts/examples/profile.example.json` |

## 11. Open questions

1. Should `income_main` be split into salary vs family support when the questionnaire says part of it is
   support? (Current plan: no split; `income_ends_month` covers the main case.)
2. Upload mode with raw bank descriptions (no category) needs a categoriser; not planned yet.
3. Clipping Normal stream draws at 0 raises the mean of zero-heavy streams (leisure, pharmacy) by ≈ 5 %.
   Revisit if the calibration backtest (plan 06 §6) is pessimistic.
