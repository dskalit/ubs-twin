# 06 — Validation and testing

Read `00-overview.md` first. The judging rubric (`evaluation/judging-rubric.md`) rewards correctness,
reproducibility, tests and communicated uncertainty; this plan produces that evidence.

## 1. Layout

```
modelling/
├── tests/
│   ├── conftest.py              shared fixtures (below)
│   ├── fixtures/
│   │   ├── ledger_small.csv     3 users × 14 months, hand-made, covers every §3.1 rule of plan 01
│   │   ├── answers_*.json       questionnaire answers fixtures
│   │   └── reference/           tiny reference-data folder (tables + sources) for unit tests
│   ├── golden/                  frozen results (see §4)
│   └── test_*.py                unit, contract, API tests named in plans 01–05
└── validation/
    ├── generality.py            §5
    ├── calibration.py           §6
    ├── mc_error.py              §7
    └── reports/                 generated markdown + PNG, committed
```

Run everything with `pytest modelling/tests` (fast suite < 60 s). Slow tests are marked
`@pytest.mark.slow` and run with `pytest -m slow`. Validation scripts run with
`python modelling/validation/<name>.py` and overwrite their report.

## 2. Fixtures (`conftest.py`)

- `reference_dir` → points the reference loader to `tests/fixtures/reference/` (env var
  `FINTWIN_REFERENCE_DIR`; default `reference-data/`).
- `small_profiles` → profiles built from `ledger_small.csv` with fixed answers.
- `alexia_profile` → dataset profile `P00001` (real `Data/`), for integration tests only.
- `example_request` → `contracts/examples/scenario-request.example.json`.

## 3. Test categories

| Category | Where defined | Rule |
|---|---|---|
| Unit tests | plans 01 §10, 02 §9, 03 §13, 04 §9, 05 §5 | one test module per source module |
| Contract tests | plan 05 §5 | examples and API outputs validate |
| Determinism | plan 03 §13 | same request → identical bytes |
| Accounting identity | plan 03 §7.7 | every path, every month |
| Economic sanity (property tests) | below | monotonic responses |

Economic sanity tests (`test_sanity.py`), each on the example profile, comparing two runs with the same
seed:
- higher `known_gross_annual_salary_chf` → higher median `net_worth_T` and goal probabilities;
- move to a city with a higher reference rent → higher rent line item;
- higher tuition → lower median `net_worth_T`;
- a forced job loss (test hook) → lower median `net_worth_T`;
- known salary → lower `Var(net_worth_T)` than unknown salary;
- more history (projected posteriors) → lower `habits` variance.

## 4. Golden tests

`tests/golden/example_result.json` = result of the example request at the committed reference data.
`test_golden.py` compares the full JSON exactly (results are deterministic). An intentional change is
recorded with `pytest --update-golden` (custom option) and the reason in the commit message.

## 5. Generality run (`validation/generality.py`)

Proves the app is not fitted to one persona.
1. Build profiles for all 1,200 synthetic users. Record exceptions, schema validity, NaN/inf, warnings by
   code, peer-group fallback levels, runtime.
2. For 100 users drawn with seed 0: run a standard tree — baseline, `start_job` (occupation matching their
   status, or `graduate` for students), `move` to another of the 15 cities — with `n_paths = 500`.
   Record exceptions, accounting-identity violations, runtime per request.
3. Report `reports/generality.md`. **Pass**: 0 exceptions, 0 schema failures, 0 NaN, 0 identity
   violations.

## 6. Calibration backtest (`validation/calibration.py`)

Checks that the Bayesian intervals are honest.
1. 200 users drawn with seed 0. For each user, build **leave-one-out** peer priors from months 1–12 of all
   other users (`build_peer_priors(history_end_month=<month 12>, exclude=[user])`), then the profile with
   `build_profile(..., history_end_month=<month 12>, peer_priors=...)` (plan 01 §9). No information from
   months 13–24 enters.
2. Simulate the baseline for months 13–24 from the observed closing cash of month 12 in **ledger mode**
   (plan 03 §7.9).
3. Compare the observed closing cash of month 24 with the simulated distribution: coverage of the central
   50 % and 90 % intervals; probability integral transform (PIT) values and their histogram (10 bins).
4. Report `reports/calibration.md` + `reports/calibration_pit.png`.
   **Target**: 90 % interval coverage in [85 %, 95 %], 50 % coverage in [42 %, 58 %], mean PIT in
   [0.45, 0.55]. Outside the target: investigate priors (plan 01 §4) before changing anything else, and log
   the decision in `00-overview.md`.
   (The prototype in `twin/` reached 96 % coverage, mean PIT 0.59: slightly too wide and pessimistic.)

## 7. Monte Carlo error (`validation/mc_error.py`)

1. Run the example request with `n_paths = 2000` for seeds 0–39 (40 seeds: with 10 the seed-to-seed sd
   itself is uncertain by ~24 %, too much for the 0.7–1.3 band) and once with `n_paths = 20000`.
2. Report, per branch: spread across seeds of `net_worth_end.p50` and each goal probability, and their
   difference to the 20,000-path run.
3. **Pass**: (a) the shown `net_worth_end_mc_se` of the median matches the seed-to-seed sd of the median
   within a ratio of 0.7–1.3 in every branch; (b) the paired median difference to the baseline
   (`delta_vs_baseline.net_worth_end_median_difference`) varies across seeds by at most
   max(1 % of the large run's baseline median, CHF 500) (sd); (c) at least 90 % of the probability estimates within
   2 standard errors (95 % expected; requiring all of 40 would fail a correct model ~87 % of the time;
   probabilities below 1 % or above 99 % in the large run are excluded, their binomial standard error is
   degenerate). The report states the standard errors shown to users. Default `n_paths` stays 2000.
   Rule (b) is reported but does not block the MVP (owner decision 2026-12-03; backlog).

## 8. Reference-data checks

`pytest` runs `python -m fintwin.reference.validate` on the real `reference-data/` (errors fail the suite)
and regenerates `reference-data/coverage-report.md`.

## 9. Gates per milestone

| Milestone | Must pass |
|---|---|
| M1 | reference unit tests, contract tests |
| M2 | profile unit tests, generality step 1 |
| M3 | reference validator on real data |
| M4 | engine unit tests, accounting, determinism, CRN |
| M5 | analysis tests, golden test, sanity tests |
| M6 | API and CLI tests |
| M7 | generality step 2, calibration target, MC error pass |
