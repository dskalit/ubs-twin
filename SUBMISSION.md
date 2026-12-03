# AI Financial Twin: submission overview

> *Don't predict the future. Make it explorable.*

This repository contains a **general Bayesian Financial Twin** for people in Switzerland. It works for any of
the 1,200 synthetic users in `Data/` and for a newly uploaded transaction history plus a short questionnaire.
The user builds a **decision tree** of life choices: study or work, a Master's or a PhD, move to another city,
change workload, take a career break, invest monthly, buy a home. For every branch the twin simulates the
distribution of future cash, net worth and goal success, month by month, and explains every number with its
source.

The twin shows **conditional consequences under stated assumptions**. It does not forecast, does not give
investment advice and never recommends a choice.

| Where | What |
|---|---|
| `modelling/` | Python package `fintwin`: profile builder, reference-data loader, scenario engine, analysis, explanations, FastAPI + CLI |
| `reference-data/` | 22 tables of official Swiss statistics and rules, each value with a `source_id` (`sources.csv`, 98 sources) |
| `contracts/` | JSON Schemas shared with the frontend, event catalogue, examples, **frontend guide** (`contracts/guide/`) |
| `plans/` | the agreed design, 00 to 07; `plans/backlog.md` lists known improvements |
| `modelling/validation/reports/` | evidence: checklist, generality, calibration, Monte Carlo error |
| `frontend/`, `persona-encoder/` | user interface and persona tooling (team members' parts) |

## 1. Run it

Requirements: Python 3.12. From the repository root:

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r modelling/requirements.txt
.venv/bin/pip install -e modelling
```

**Reproduce the demo scenario (one command, about 3 seconds):**

```bash
cd modelling
../.venv/bin/python -m fintwin.api.cli run \
  --request ../contracts/examples/scenario-request.example.json --out demo-result.json
```

The request is for Alexia (synthetic user P00001, a student in Lausanne), with 2,000 simulated futures per
branch, seed 0 and a 5-year horizon. The tree is: baseline / start working now / Master's at UNIL, then a job in
Lausanne or a move and a job in Zurich. The output validates against `contracts/scenario-result.schema.json`
and is byte-identical on every run with the same seed (`contracts/examples/scenario-result.example.json` is
this output).

**API for the frontend:**

```bash
cd modelling && ../.venv/bin/uvicorn fintwin.api.app:app --port 8000   # docs at http://localhost:8000/docs
```

**Tests and validation:**

```bash
cd modelling && ../.venv/bin/python -m pytest -q            # full suite (710 tests)
../.venv/bin/python validation/generality.py                # all 1,200 users, 100 scenario runs
../.venv/bin/python validation/calibration.py               # out-of-sample backtest, 200 users
../.venv/bin/python validation/mc_error.py                  # Monte Carlo error, 40 seeds
```

The frontend team's step-by-step guide is in `contracts/guide/README.md`: endpoints, questionnaire,
scenario recipes, how to read and display the result, errors.

## 2. The model

### 2.1 Pipeline

```
transactions + questionnaire ──▶ 01 profile (Bayesian posteriors)  ─┐
official statistics + rules  ──▶ 02 reference data (with sources)   ├─▶ 03 scenario engine (Monte Carlo, monthly)
decision tree of events      ──────────────────────────────────────┘        │
                                                                             ▼
                                         04 analysis: quantiles, goals, drivers, uncertainty, value of information
                                                    + explanations (trace of every number, citations)
```

No language model is in the calculation path. All text is generated from templates that only restate numbers the
engine computed.

### 2.2 Profile: what the twin learns from the past (plan 01)

Transactions are mapped to categories. Each recurring category (rent, groceries, health insurance, income, …)
is a **stream**; irregular ones (bonus, travel, study costs) are **events**.

- **Empirical-Bayes peer priors.** For each category the prior is estimated from peers with the same employment
  status and age band (falling back to the status, then to everyone). For streams, a Normal-Inverse-Gamma prior on
  the monthly amount: `μ0 = median(peer means)`, `κ0 = clip(within / between, 1e-3, 5)` (the hierarchical
  weight: the prior counts as κ0 months of data), `α0 = 3`, `β0 = within · (α0 − 1)`.
- **Conjugate posteriors.** Streams: NIG update
  `κn = κ + n`, `μn = (κμ + n x̄)/κn`, `αn = α + n/2`, `βn = β + SS/2 + κn(x̄ − μ)²/(2κn)`.
  Events: Beta-Bernoulli occurrence per eligible calendar month (seasonality learned from the population) and an
  NIG on the log size.
- **Personal factors.** Own amount divided by the official reference for the person's context (e.g. own rent /
  median rent for the city and flat size). They carry the person's level into a new context.
- **Questionnaire.** Goals, risk tolerance, spending flexibility, education, planned changes. Missing answers get
  a labelled default that is listed as an assumption.

### 2.3 Scenario engine: one month of one simulated future (plan 03)

Every simulated future (path) first draws the profile's parameters from their posteriors. That is the Bayesian
layer: parameter uncertainty is always propagated. The path then moves month by month in a fixed order:

1. **Timeline.** Apply the decision-tree events active at month t (new job, studies, move, home purchase, …).
2. **Employment.** A job can be lost with a monthly hazard from labour-market statistics, scaled by the relative
   unemployment of the canton and age band. Duration is geometric. Unemployment benefits follow the AVIG rules
   (contribution months, maximum benefit months, replacement rate).
3. **Income and costs.**
   - Net pay = gross − social contributions (AHV/IV/EO, ALV, BVG by age, NBU) − income tax (canton, household).
   - Gross pay = `exp(μ_ln + σ_ln z) × workload × wage index`, from the published salary percentiles.
   - Context costs (rent, health insurance, transport, tuition) = reference value × personal factor. After a
     move, the rent and health factors are only partly carried over: `clip(f^0.5, 0.5, 2)`.
   - Habit costs follow inflation, a lifestyle response to an income change (published elasticities) and
     flexibility cuts when cash is low.
4. **Cash.** `cash ← cash + inflow − outflow`. Below the credit limit, flexible spending is cut first. The rest
   is recorded as a **funding gap**: debt that counts against net worth, so a branch that runs out of money never
   looks better.
5. **Saving.** Money above the emergency buffer is moved to investments (a transfer, not a cost).
6. **Interest.** Savings or overdraft rate on cash; loans and mortgages amortise as `principal · (1+r)^(1/12) −
   principal part`.
7. **Returns.** `investments · exp(ret_t)` with `ret_t ~ Normal(m/12 − s²/24, s/√12)`, where (m, s) depends on the
   risk tolerance. The home value follows the property price index.

**Accounting identity**, tested on every path, month and branch:
`cash_t − cash_{t−1} = inflow_t − outflow_t + unfunded_t − saving_t + interest_t`,
and `net worth = cash + investments + home value − debt`.

**Randomness.** Every random quantity uses its own named random stream derived from the request seed. Branches
therefore share the same futures until they diverge (common random numbers), and the same request gives the
same bytes.

### 2.4 Analysis and explanation (plan 04)

For each branch the result contains:
- yearly or monthly quantiles of cash, net worth and debt;
- the probability of each goal, with its Monte Carlo standard error;
- the end net worth with the Monte Carlo standard error of every quantile (from order statistics);
- a split by shocks (job loss or not);
- the drivers of the difference to the baseline;
- an uncertainty breakdown (how much of the spread comes from which source);
- the value of information (which answer would narrow the result most);
- per goal: the range of liquid assets at the target date, the gap of the median to the target and the first month
  the median reaches it;
- a comparison with any other branch (`compare_to`, paired paths), not only with "nothing changes", and the month
  from which a branch stays ahead (break-even) and the month of lowest cash;
- **conflict sentences** when a goal's chance is clearly lower than on the comparison branch (at least 15 points
  and more than 2 Monte Carlo standard errors), e.g. "'Emergency savings' by 2029-12: chance 1 % on this path vs
  95 % on 'Job now' (94 points lower)".

The **expected path** has a trace for every line item. Each number shows the inputs it came from, with their
origin: profile, reference, user, rule or config.

**Checkable justifications.** Every reference input carries a `source_id`, which resolves to the publisher,
dataset, URL and licence. It also carries a `source_note` that says where the number is in the official
publication: file, sheet, column and row. Salary traces list the published 25th percentile, median and 75th
percentile, so a user can open the FSO table and find the same number. The frontend guide
(`contracts/guide/05-reading-the-result.md`) shows how to display this.

## 3. Choices the twin can compare

| Choice | Template | What drives the result |
|---|---|---|
| Start a job (occupation or graduate job) | `start_job` | FSO salary percentiles by occupation/region or by degree, field and years since graduation; net pay by canton |
| Study: Bachelor, Master | `start_studies` | tuition by institution and nationality; income during studies (keep, reduce or none) |
| PhD | `start_studies` (`level = phd`) | paid as a doctoral researcher according to the published salary scale by year of the PhD (ETH Zurich, EPFL, UZH, UNIL; other institutions: the SNSF minimum of CHF 50,000, with a warning); normal net pay; no job loss during the fixed-term contract; afterwards PhD graduate salaries |
| Move to another city / new flat | `move` | official rents by city and number of rooms, health premiums by region, transport, regional wages |
| Change workload, career break | `change_workload`, `career_break` | pay scaled by workload; items paused |
| Invest monthly | `invest_monthly` | return distribution by risk tolerance |
| Buy a home | `buy_home` | FINMA/SBVg affordability rules (20 % own funds, 10 % hard equity, 5 % imputed rate, one-third rule), property price index, mortgage rates; marked infeasible if the rules fail |
| One-off or recurring changes (e.g. a car, an income cut, a new cost) | `one_off`, `recurring_change` | amounts given by the user, indexed to prices |
| Job loss | automatic in every branch with a job | labour-market hazard by canton and age, AVIG benefits |

The full parameter list is `contracts/event-catalog.json` (served by `GET /catalog/events`).

## 4. Data provenance and licences

- **People:** only the synthetic data in `Data/` provided by the challenge. No real personal data. An upload is
  processed in memory and cached locally only.
- **Reference data:** 22 tables in `reference-data/tables/`. Every row has a `source_id`, a `quality` flag and a
  `notes` locator. `reference-data/sources.csv` records, for each of the 98 sources:
  - provider, dataset, code, URL, reference period and retrieval date;
  - **licence** and attribution.

  Providers:
  - FSO: salary structure survey, graduate survey, rents, prices, unemployment;
  - SNB: interest rates;
  - FOPH: health premiums;
  - ESTV: income tax;
  - Fedlex and BSV: AHV/IV/EO, BVG, AVIG;
  - FINMA and SBVg: mortgage rules;
  - cantonal employment offices and the ILO: labour market;
  - BWO, Wüest Partner and Comparis: property prices and asking rents;
  - universities and the SNSF: tuition and doctoral salary scales;
  - Eurostat/GISCO: regions;
  - transport operators: fares.
- **Licence handling:** only figures are reproduced, with the source reference. Raw files are not redistributed
  unless the licence allows it.
- `reference-data/checks.csv` lists automated plausibility checks.
- **No invented values.** A value that could not be sourced is either missing (and the lookup falls back, e.g.
  city → canton → Switzerland, which the trace shows) or marked `placeholder` and listed in the result's
  `assumptions` for the user to check.

## 5. Validation evidence (plan 06)

| Report | What it shows | Result |
|---|---|---|
| [`checklist.md`](modelling/validation/reports/checklist.md) | one automated test per item of the judges' technical-validation checklist: cash identity, net worth, transfers, loans, scenario isolation, edge cases, monthly vs. yearly, gross vs. net, inflation, reproducibility | 27 tests pass; 1 item not applicable (single currency) |
| [`generality.md`](modelling/validation/reports/generality.md) | profiles of all 1,200 synthetic users; scenario runs for 100 random users | 0 errors, 0 schema violations, 0 NaN, 0 identity violations |
| [`calibration.md`](modelling/validation/reports/calibration.md) | out-of-sample backtest: build from months 1–12, predict month 24, 200 users | 90 % interval covers 92 %, 50 % interval 55 % (both on target); mean PIT 0.60 (target 0.45–0.55): **slightly pessimistic, reported, not tuned** |
| [`mc_error.md`](modelling/validation/reports/mc_error.md) | is the shown Monte Carlo error honest? 40 seeds at 2,000 paths vs. one run at 20,000 | shown SE / observed sd 0.87–1.12 (target 0.7–1.3); goal probabilities within 2 SE |

The full test suite also covers the posterior updates, net pay (contribution ceilings, BVG thresholds, tax interpolation), every event
template, the API contracts and a golden end-to-end result.

## 6. Limitations (stated in the results and in `plans/backlog.md`)

- **Synthetic data.** The provided transactions are not price-calibrated to Swiss official statistics. Personal
  factors can therefore be extreme. The partial carry-over limits how far they reach into a new context.
- **Calibration.** The backtest is slightly pessimistic (mean PIT 0.60). It is reported as found; nothing was
  tuned to pass it.
- **Monte Carlo precision.** At 2,000 paths, differences between branches can carry a Monte Carlo error of up to
  about CHF 2,000. The result shows the standard error, and headline numbers are rounded to it.
- **Simplifications** (each stated in the trace or the assumptions):
  - pension (BVG) savings are not tracked as an asset;
  - the household type for tax is approximated;
  - after unemployment, the person returns to the same salary;
  - after studies (Master or PhD) without a following job, no unemployment benefit is paid;
  - universities without a published doctoral scale in the data get the SNSF minimum, a floor;
  - the mortgage rate is constant over the horizon;
  - moving abroad and questionnaire-only profiles are not implemented (backlog).
- **Not advice.** Every result carries a disclaimer. The text describes simulated futures and never ranks
  choices.

## 7. Where to read more

- Design: `plans/00-overview.md` (start here; decision log in §7), then plans 01–07.
- Frontend integration: `contracts/guide/README.md`.
- Contract versions: `contracts/CHANGELOG.md`.
- Known improvements: `plans/backlog.md`.
