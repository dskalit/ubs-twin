# 00 — Overview: AI Financial Twin model

## 1. Goal

Build a **general** Financial Twin backend that works for any new user, not only the demo persona:

1. Analyse a user's past transactions and answers to a questionnaire → a **personal profile** that describes
   their spending behaviour, income, shock exposure and goals as Bayesian posteriors.
2. Combine the profile with **reference data** (official statistics with cited sources: salaries, rents,
   health insurance, taxes, tuition, rates, labour market).
3. Let the user build **scenarios as a decision tree** (study, job, move, buy a home, …; choices made later
   are branches) and compute, for every branch, the distribution of future cash, net worth and goal
   success with **Bayesian Monte Carlo**.
4. Explain every number: where it came from (profile, reference table with source, user input, rule)
   and which uncertainties drive the spread.

The challenge framing (README.md): *"Don't predict the future. Make it explorable."* The twin shows
conditional consequences under stated assumptions; it never recommends a decision.

### Non-goals

- No forecasting accuracy claims, no investment advice, no recommendation of a "best" choice.
- No real personal data. Only the synthetic data in `Data/` and public reference data with licences checked.
- No LLM in the calculation path. Any generated text must only restate numbers produced by the engine.
- No Monte Carlo *without* the Bayesian layer: parameter uncertainty must always be propagated.

## 2. Architecture

```
 Transactions + questionnaire          Reference data (shared facts)          Scenario engine
┌───────────────────────────┐     ┌──────────────────────────────┐     ┌────────────────────────────┐
│ 01 Profile builder        │     │ 02 reference-data/tables/*.csv│     │ 03 Decision tree of events │
│ • ingest + categorise     │     │ • one schema for every value  │     │ • Bayesian Monte Carlo     │
│ • peer priors (emp. Bayes)│ ──▶ │ • sources.csv (citations)     │ ──▶ │ • monthly state update     │
│ • conjugate posteriors    │     │ • geo fallbacks city→canton→CH│     │ • shocks, rules, branches  │
│ • personal factors        │     │                               │     │ 04 Analysis + explanation  │
│ • goals, preferences      │     │                               │     │ • goals, confidence, VOI   │
└───────────────────────────┘     └──────────────────────────────┘     └────────────────────────────┘
            │                                                                       │
            └──────────── contracts/profile.schema.json ─────┐   contracts/scenario-result.schema.json
                                                             ▼                      ▼
                                              05 API (FastAPI)  ◀──────▶  frontend/ (teammate)
```

Data flow for one user session:

1. Frontend uploads transactions (or picks a synthetic profile) and questionnaire answers → `POST /profiles`.
2. Backend builds the profile (01) using reference data (02) for personal factors → returns `Profile`.
3. User builds a decision tree in the frontend using `GET /catalog/events` → `POST /scenarios/run`.
4. Engine (03) simulates every branch + baseline, analysis (04) adds goal probabilities, uncertainty
   breakdown, value of information and traces → returns `ScenarioResult`.

## 3. Repository layout and ownership

The challenge folders `Data/`, `docs/`, `evaluation/`, `examples/`, `faq/`, `resources/`, `starter-kit/`
and the root `README.md` are **read-only** (provided material). `twin/` is the first prototype: frozen,
reference only; new code must not import from it (ideas such as the NIG/Beta classes may be re-implemented).

```
ubs-twin/
├── CLAUDE.md                  working agreement for agents
├── plans/                     this folder
├── contracts/                 shared data formats (JSON Schema + catalogues + examples)
├── reference-data/            tables with sources (owner: modelling owner)
│   ├── README.md              short schema summary, pointer to plan 02
│   ├── catalog.csv            list of all planned tables, priority, status
│   ├── sources.csv            one row per source (citation data)
│   ├── tables/                cleaned tables, one CSV per table
│   ├── raw/                   downloaded originals (git-ignored unless licence allows)
│   └── scripts/               build_<table>.py: raw → tables (reproducible)
├── modelling/                 the general twin model (owner: modelling owner)
│   ├── README.md
│   ├── requirements.txt
│   ├── config/                model configuration as data (category map, prior settings, defaults)
│   ├── src/fintwin/
│   │   ├── profile/           plan 01
│   │   ├── reference/         plan 02 §7 (loader, lookups, fallbacks, citations)
│   │   ├── events/            plan 03 §4 (one module per event template)
│   │   ├── engine/            plan 03 §5–§9 (tree, random streams, state, monthly step)
│   │   ├── analysis/          plan 04 §2–§5
│   │   ├── explain/           plan 04 §7 (traces, citations, text templates)
│   │   └── api/               plan 05 (FastAPI app + CLI)
│   ├── tests/                 plan 06
│   └── validation/            plan 06 §5–§6 (calibration and generality reports)
├── frontend/                  owner: frontend teammate (consumes contracts/ only)
├── research/                  background material (papers, decks); not used by code
└── twin/                      frozen prototype
```

| Area | Owner | Others may |
|---|---|---|
| `modelling/`, `reference-data/`, `plans/` | Modelling owner (repo user) | read |
| `contracts/` | Modelling owner, changes agreed with the frontend teammate | propose changes |
| `frontend/` | Frontend teammate | read |

## 4. Conventions (apply to all code)

- **Python 3.12**, package `fintwin` under `modelling/src/`, installed in editable mode
  (`pip install -e modelling` once a `pyproject.toml` exists; milestone M1 creates it).
- Dependencies (pin in `modelling/requirements.txt`): `numpy`, `pandas`, `scipy`, `jsonschema`,
  `fastapi`, `uvicorn`, `pydantic>=2`, `pytest`, `python-multipart` (uploads), `httpx` (FastAPI test client).
  Nothing else without a decision-log entry.
- **Money**: CHF, `float`, rounded to 2 decimals only when serialising. Never mix currencies inside the
  engine; foreign amounts are converted at load time with the rate recorded in the trace.
- **Time**: monthly steps. Months are strings `YYYY-MM` at interfaces; inside the engine month index
  `t = 0 … T-1` where `t = 0` is `start_month`. Annual rates in tables are converted to monthly as
  `(1 + r) ** (1/12) - 1` for compounding quantities, `r / 12` only where a plan says so explicitly.
- **Signs**: in the ledger, inflows > 0 and outflows < 0. In the profile and engine, amounts are stored
  positive and the line-item `direction` (`in` / `out`) carries the sign.
- **Nominal vs real**: the engine computes nominal CHF. Results add real values (deflated by the path's
  own price index to `start_month` prices) where the result contract asks for them.
- **Determinism**: the same request (including `seed`) must produce byte-identical results. All randomness
  goes through named random streams (plan 03 §6). No global `np.random` calls, no time-based seeds,
  no iteration over unordered sets when it affects output order.
- **Vectorisation**: simulate all paths at once (`numpy` arrays of shape `(n_paths,)`), loop over months.
- **Configuration as data**: tunable numbers (prior strengths, defaults) live in `modelling/config/*.json|csv`
  with a comment field; facts about the world live in `reference-data/`; nothing is hard-coded in Python
  except physical constants of the model (e.g. 12 months per year).
- **Style**: type hints everywhere, dataclasses or pydantic models for structured data, docstrings stating
  units. Functions ≤ ~60 lines. Module names follow the folder plan exactly.
- **Errors**: invalid user input → `ValueError` subclasses with a message a user can understand;
  the API maps them to HTTP 422. Missing reference data never crashes: fall back and add a warning.

## 5. Glossary

| Term | Meaning |
|---|---|
| Profile | Output of plan 01: the twin's knowledge about one person at `as_of_month`. |
| Category | A spending or income category of the ledger (e.g. `groceries`), mapped to a model class. |
| Class | How scenarios treat a category: `income`, `habit_cost`, `context_cost`, `decision_cost`, `shock` (plan 01 §3.2). |
| Model | Statistical model of a category: `stream` (a value every month; Normal with Normal-Inverse-Gamma posterior) or `event` (happens in some months; Beta-Bernoulli occurrence × log-normal size). |
| Personal factor | Person's level relative to the reference value for their context (e.g. rent ÷ reference rent). |
| Reference value | A number from `reference-data/tables/` with a `source_id`. |
| Event template | A user choice type (start_studies, start_job, move, …) defined in `contracts/event-catalog.json`. |
| Decision tree | Nodes containing events; every root-to-leaf path is a **branch** = one scenario. |
| Baseline | The branch with no user events: current behaviour continues. Always computed. |
| Path | One simulated future inside a branch (Monte Carlo sample). |
| Epistemic | Uncertainty about parameters (person's habits, future salary level, macro averages). |
| Aleatory | Randomness given the parameters (month-to-month noise, shock occurrences). |
| Expected path | Deterministic path with parameters at posterior means and shocks at their expectation; used for explanations. |
| Trace | Formula + inputs (+ source ids) explaining one line item over a span of months. |

## 6. Milestones

Each milestone ends with its tests green and the listed artefacts committed.

| ID | Content | Plans | Done when |
|---|---|---|---|
| M0 | Folder structure, plans, contracts with examples | all | Examples validate against schemas (done 2026-12-03) |
| M1 | `pyproject.toml`, package skeleton, reference loader + `geo`, `fields_of_study`, `occupations` catalog tables, `sources.csv` validator | 02 §3–§7, 05 §2 | `pytest modelling/tests/test_reference_*.py` green |
| M2 | Profile builder for any ledger + questionnaire mapping; profiles for all 1,200 synthetic users | 01 | Generality run: 1,200 profiles, 0 exceptions, all validate against `profile.schema.json` |
| M3 | Priority-1 reference tables collected with sources | 02 §5 | `reference-data` validator green, coverage report shows every catalog key resolvable |
| M4 | Engine core: tree, random streams, monthly step, templates `start_studies`, `start_job`, `move`, `one_off`, `recurring_change`; expected path with traces | 03, 04 §7 | Accounting-identity, determinism and common-random-numbers tests green |
| M5 | Analysis: goal probabilities, confidence, uncertainty breakdown, value of information; full `ScenarioResult` | 04 | Result for the example request validates against schema; golden test stored |
| M6 | API (FastAPI) + CLI; frontend integration | 05 | Contract tests on all endpoints green |
| M7 | Validation reports (calibration backtest, MC error, generality); phase-2 templates (`buy_home`, `change_workload`, `career_break`, `invest_monthly`) | 06, 03 §4 | Reports in `modelling/validation/reports/`, coverage 85–95 % |

M3 (data collection) can run in parallel with M2 and M4: the engine uses the fallback/placeholder rows
until real rows exist.

## 7. Decision log

| Date | Decision | Why |
|---|---|---|
| 2026-12-03 | Bayesian Monte Carlo (sample parameters from posteriors per path, then simulate shocks) instead of closed-form moments | Handles non-linear rules (tax, overdraft, unemployment eligibility) exactly; still deterministic via fixed seed and named streams |
| 2026-12-03 | User choices, including later choices, are branches of a decision tree; uncontrolled large shocks (job loss) are sampled inside Monte Carlo and reported as splits | Choices must be compared side by side; shocks are probabilistic |
| 2026-12-03 | User-facing Bayesian features in scope: (1) confidence that grows with data, (3) uncertainty breakdown by source, (4) value of information | Agreed with owner |
| 2026-12-03 | Personal factors connect current behaviour to new contexts: new amount = reference value for new context × personal factor | Generalises to any user and any city/job without persona-specific code |
| 2026-12-03 | Streams modelled on the natural CHF scale (Normal, NIG posterior, draws clipped at 0); event sizes log-normal | Natural scale is explainable ("CHF 541 ± 108"); event sizes are skewed |
| 2026-12-03 | New code lives in `modelling/` (package `fintwin`) and `reference-data/`; `twin/` frozen | Clean separation from prototype |
| 2026-12-03 | API: FastAPI service with JSON contracts in `contracts/` | Frontend can build against example files before the engine exists |
| 2026-12-03 | Plan audit fixes (owner approved "apply all"): explicit `as_of_date`, never the system clock (01 §2–3) | The clock dropped December for every user and broke determinism |
| 2026-12-03 | Job loss also for the current job (`jobloss/current`, gross from net by inverse net pay) (03 §7.2, §7.5) | Baseline had no job-loss risk, so every comparison with it was biased |
| 2026-12-03 | Event sizes: σ fixed at posterior mean, size cap at `size_cap_z` (01 §5) | Inverse-Gamma σ² gave infinite-mean sizes (CHF 6M bonuses), breaking variance-based features |
| 2026-12-03 | Confidence = aleatory share of the 12-month net-flow variance (01 §8) | The old ratio saturated at ≈ 0.97 for every user |
| 2026-12-03 | Job streams keyed by job slot `job<k>`, not event id (03 §6) | Sibling job branches must share salary luck (common random numbers) |
| 2026-12-03 | Reference: stat preference median → mean, uprating `value_at`, tax at canton level, no ALV solidarity, BVG limits, placeholder source exempt (02) | Matches what the sources publish and current law |
| 2026-12-03 | Analysis re-runs at `analysis_n_paths`; targets 3 branches < 10 s, 9 < 25 s (03 §10, 04 §4) | 15 s with full-size re-runs was not reachable |
| 2026-12-03 | Calibration: leave-one-out peer priors from months 1–12, ledger mode defined (06 §6, 03 §7.9) | Avoid leaking months 13–24 into the test |
| 2026-12-03 | Health deductible: config default (300 adults, 0 children) shown as assumption; questionnaire question deferred | Avoid a contract change for the frontend now |
| 2026-12-03 | Builder and reviewer agents run on Sonnet | Owner's usage budget |
| 2026-12-03 | Units `CHF/hour`, `years` added; 80 % ALV rate also for low earners (`alv_low_income_threshold_monthly`) (02 §3, §5.10; 03 §7.5) | Minimum wages are hourly; AVIG Art. 22 para. 2 matters for young graduates |
| 2026-12-03 | ALV benefit length by contribution months (260 vs 400 allowances); NBU capped at its ceiling (02 §5.10, 03 §7.2, §7.5) | AVIG Art. 27; review of tax/rules branch |
| 2026-12-03 | Period fallback: if no period ≤ requested, use the earliest later one with a warning (02 §6) | Some sources publish only next year's values (SUPSI 2027) |
| 2026-12-03 | Reference API: immutable `RefValue` carrying its own warnings, `LogNormalRef`, `period` on distribution/interpolate, `resolve_city(canton=)`, import from `fintwin.reference.lookup` (02 §7) | M1 review: global `warnings` is not deterministic or thread-safe |
| 2026-12-03 | After data check: job-loss hazard × canton and age relative risks; graduate salary × regional wage factor; tax rate read at wage-deflated income; rules resolve by scope canton → CH; reference warnings collected per run (03 §4.1–4.2, §7.2–7.5, §7.10; 01 §6) | Data has CH-only hazards and no graduate geography; moves and city choices must still differ in an explainable way |
| 2026-12-03 | Profile: per-person eligible event months = population months ∪ own occurrence months; self-employed workload default 100 (01 §4.3, §7) | M2 report: own off-season occurrences were being discarded |
| 2026-12-03 | Profile: absent stream categories are zero observations; zero-total peers included in priors with a variance floor; category names normalised; shared `fintwin/rng.py` (01 §3, §4.2, §9) | M2 review: peer rent was added for people without rent; uploads with capitalised names were double-counted |
| 2026-12-03 | Credit limit: cash floor `−credit_limit_chf` (placeholder 10,000); beyond it flexible spending is cut, the rest accumulates as an interest-free funding gap counted in debt/net worth; floor = min(−limit, starting cash) (03 §7.7) | M4: a student baseline compounded 12 % overdraft to −CHF 278k, which no bank allows and explains nothing |
| 2026-12-03 | Engine review: a move rescales current pay by canton net-pay ratio; lifestyle ratio deflated and vs. total income; cohort-based expected benefits; start_month > as_of_month; thresholds wage-indexed; every cut traced (03 §3, §4.3, §7.2, §7.4, §7.5) | M4 review findings |
| 2026-12-03 | Add `python-multipart` and `httpx` dependencies (00 §4) | Standard FastAPI upload parsing and test client instead of a hand-written multipart parser (robustness, security) |
| 2026-12-03 | API: upload `as_of_date` field; cache-key scope (data files, event catalogue, no api.json); early size checks (05 §2–§3) | M6 review |
| 2026-12-03 | Analysis: bootstrap SE + "no measurable change" below 2 SE for breakdown/VOI; outcomes excluded from drivers; index inputs traced; assumptions include defaults and the job-loss hazard; contract example regenerated from real output (04 §3, §4, §7) | M5 review: noise-level numbers were shown as precise |
| 2026-12-03 | `income_tax` uses ESTV 2018 (latest published file) until a newer export exists | Later years only in the interactive ESTV tool |
| 2026-12-03 | Rent factor carried over only partly after a context change: `clip(factor^0.5, 0.5, 2)`, configurable per category (03 §7.3, §11; 01 §6) | Full carry-over gave implausible rents (P00042: shared room in Zurich ≈ CHF 1,960); synthetic rent factors have median 1.8 |
| 2026-12-03 | Health-insurance factor uses the same partial carry-over as rent after a context change (03 §7.3, §11; 01 §6) | Synthetic ledger has ≈ CHF 370/month health for every household type, so couples/families get factor ≈ 0.25 and would pay a quarter of the reference premium after a move |
| 2026-12-03 | `abroad.csv`: metric `net_earnings_monthly` (stat `mean`, OECD average worker) instead of `median_net_earnings_monthly`; `health_insurance_monthly` only where health is a separate premium (02 §5.11) | No median source covers all 9 countries; in most countries health is a payroll contribution already in the tax wedge |
| 2026-12-03 | Medians get a Monte Carlo standard error (`summary.net_worth_end_mc_se`, order statistics; result schema 1.1.0, additive); default `n_paths` stays 2000; plan 06 §7 pass rule now checks the shown SE and the paired differences (04 §2, §7.3; 05 §1.1; 06 §7) | MC validation: medians vary 1.6–2.0 % across seeds at 2000 paths; ~31k paths needed for 1 %; owner chose to show the error and keep runs ~1 s |
| 2026-12-03 | Calibration miss (mean PIT 0.60) accepted for the MVP; causes and fixes recorded in `plans/backlog.md` | Owner: focus on a working product first |
| 2026-12-03 | MC validation uses 40 seeds; rule (b) (paired-difference precision) reported, not blocking; plan 04 no longer claims paired differences are much more precise (04 §2, 06 §7, backlog 8b) | 10 seeds give a too-noisy sd; CRN gain is small for structurally different branches |
| 2026-12-03 | MC rule (c): at least 90 % of probability estimates within 2 SE instead of all (06 §7) | With 40 estimates at nominal 95 %, "all within" passes a correct model only ~13 % of the time |
| 2026-12-03 | Known salary offer keeps the job's reference pay progression at the offer's position (z*) instead of staying flat (03 §4.2) | An 85k graduate offer gave a median net worth of 61k vs 118k with an unknown salary; VOI already assumed the progression |
| 2026-12-03 | demo2 asks for expected path, uncertainty breakdown and value of information in a separate on-demand run per choice sheet (plan 10) | Batched goal-scoring runs stay fast; the explanations are shown where the user looks at one choice |
| 2026-12-03 | Phase 2 templates implemented with the rules in 03 §4.6 (workload factor through net pay, paused jobs for breaks, portfolio-wide risk for `invest_monthly`, `buy_home` checks after simulation incl. cash at purchase, purchase includes a move, constant mortgage rate, one purchase per branch); event catalogue 1.1.0, `enabled_phase` 2, contract versions compared by major version (03 §4.6, 05 §1.1) | Plan was silent on these details; choices of the implementing agent, reviewed |
| 2026-12-03 | Final round (plan 07): PhD as paid doctoral employment from official salary scales; `source_note` locator on reference trace inputs and published salary percentiles (result schema 1.2.0); checklist tests; `SUBMISSION.md` | Owner: PhD vs. job was misleading; predictions must be checkable against official documents; judges' technical-validation checklist |
| 2026-12-03 | PhD implementation details (07 §A): the scale value is the actual salary (no workload scaling: `start_studies` has no workload parameter; the scale's own workload is in the notes); SNSF `CH` row = band minimum CHF 50,000, `official_derived`; PhD duration defaults to 8 semesters (SNSF funding period, listed as an assumption); the catalogue drops the fixed default of `side_income_mode` (`keep_current` for Bachelor/Master, `none` for PhD); event catalogue 1.2.0 | No published typical PhD duration (review: a missing duration must not fail the request) and no per-year SNSF steps; the engine must tell "not given" from `keep_current` |
| 2026-12-03 | Final round for the frontend (plan 09 §7): goal readings and conflict lines (15 points and 2 SE), `compare_to` with paired deltas, `cash_low`, `break_even`, `options.balances`; result 1.3.0, request 1.1.0; questionnaire-only start via header-only upload (guide only) | Frontend design needs them for the pitch story; numbers must come from the engine, not the UI |
