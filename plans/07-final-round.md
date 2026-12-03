---
noteId: "40ed9581ef6a11f18b500b58daed47eb"
tags: []

---

# 07 — Final round before submission (4 December 2026, 12:00)

Agreed with the owner on 2026-12-03 ("do the PhD salary and everything else useful; predictions must be
justified so the user can check them against the official documentation"). Read `00-overview.md` first.
Scope is limited to what improves the judged categories (`evaluation/judging-rubric.md`) without
destabilising working parts. Out of scope (stay in `backlog.md`): moving abroad, questionnaire-only
profiles, health premium per person, raw-description categoriser, accounts.

## A. PhD as paid employment (plan 03 §4.1)

In Switzerland, doctoral candidates are employed by their university on a fixed-term contract.
Today `start_studies` with `level = phd` has no salary, so "PhD vs. job" is misleading.

**Data (plan 02).** New table `reference-data/tables/doctoral_salaries.csv`. Keys: `geo` (institution id or
`CH`), `year_of_phd` (1, 2, 3, 4+). Metric `gross_annual_salary` (CHF/year, stat `value`), from official
salary scales:
- the Swiss National Science Foundation (SNSF) doctoral salary scale as the national reference (`CH`);
- institution-specific scales (ETH Zurich, EPFL, others with an official published scale) where available.

Every row has a `source_id` with a URL to the published scale and a `notes` locator (page, table, row).
Never invent a value: if a scale is not found, there is no row and the national scale is used
(`fallback_level = country`).

**Engine.** `start_studies` with `level = phd`:
- From `s` to `e`, employment mode is `doctoral` (employed, fixed-term).
- There is a salary item `salary:<event_id>` with a known gross per year of the PhD, looked up by
  institution, then `CH`. It is scaled by `workload_pct`; doctoral contracts are often 100 % (SNSF), and
  the default is the scale's own workload.
- Net pay goes through the normal net-pay path (social contributions, BVG, tax of the canton of residence).
- There is no salary uncertainty (published scale).
- There is no job loss during the PhD; the contract is fixed-term. After `e`, the normal unemployment rules
  apply if no job follows.
- Tuition is still charged (doctoral fees from `tuition.csv` where present).
- `side_income_mode` defaults to `none` for a PhD. The current `income_main` (e.g. parents' support) ends;
  `keep_current` keeps it in addition.
- At `e`, `education.highest_completed = phd`. A following `start_job` with `graduate` uses the existing
  `salaries_graduates` rows for `phd`.

The trace shows the scale value per year of the PhD with its source and the locator.

**As implemented (decision log 2026-12-03).** Rows exist for ETH Zurich, EPFL, UZH (80 % contract) and UNIL; the
SNSF row `CH` is the minimum of its published band (CHF 50,000–55,000) for every year. The scale value is the
salary as published (not rescaled by workload). Without `duration_semesters` a PhD lasts 8 semesters (SNSF funding period, listed as an assumption). The doctoral salary follows the wage index after the start, like every salary. After `e` without a job the person is `not_working` with no unemployment benefit (same as after a Master; stated limitation). The catalogue has no
fixed default for `side_income_mode`; the engine applies `none` for a PhD and `keep_current` otherwise. The
graduate job after a PhD uses a new job slot.
The event catalogue gets help text: "PhD: paid as a doctoral researcher according to the published salary
scale".

## B. Justifications the user can check (plan 04 §7)

1. **Source locator on every reference input.** Trace inputs with `origin = reference` or `rule` get an
   optional `source_note`: the `notes` of the reference row used (e.g. "FSO EHA su-d-15.11.03.17 sheet
   TA3E61-2: UH Master, field …, column 'Median'"). The user can then find the exact number in the official
   file. Result schema `1.2.0` (additive, optional field on `trace_input`). The same field is added to
   `assumptions[]` items.
2. **Published salary percentiles.** Salary traces (graduate, occupation, doctoral) list the published
   25th percentile, median and 75th percentile as separate inputs with their `source_id` and
   `source_note`, not only the median and a derived log sd. Graduate salaries list them for 1 and 5 years
   after graduation. Where the table has no quartiles, only the median is listed and the trace says so.
3. The frontend guide (`contracts/guide/05`) explains how to show these: "Official figure: CHF 91,800
   (median), 25 % earn less than CHF X, 25 % more than CHF Y — FSO graduate survey 2025, sheet …, link".

## C. Evidence for judges (plan 06)

1. **Checklist tests** (`evaluation/technical-validation.md` §2–§6) as `modelling/tests/test_checklist.py`,
   one test per item, on the real engine:
   - cash identity;
   - net worth = assets − liabilities;
   - a cash → investment transfer does not reduce net worth;
   - principal repayment reduces cash and debt, while interest is an expense;
   - scenario isolation (changing one parameter changes only the expected outputs);
   - zero income;
   - zero interest rate;
   - negative investment return;
   - higher tuition does not lower education costs;
   - a loan paid off never goes below 0;
   - a missing input gets a labelled assumption;
   - negative cash is flagged as a funding gap or infeasible;
   - monthly vs. yearly consistency (the `year` points equal the `month` series at those months);
   - gross vs. net with no double-counted tax;
   - inflation applied consistently;
   - reproducibility (same seed gives identical bytes).

   Each test's docstring cites the checklist item.
2. **Report** `modelling/validation/reports/checklist.md`: the table "checklist item → test → result", plus
   links to the generality, calibration and Monte Carlo reports.
3. **Submission overview** `SUBMISSION.md` at the repository root: what the twin does, how to run it,
   the model description (state, monthly transition, equations), data provenance and licences, how to
   reproduce the demo scenario (one command), validation evidence, limitations. It links to plans,
   reports and the frontend guide. Written by the modelling owner's coordinator after A–C1 are merged.

## Acceptance

- A: a test with P00001 shows "PhD at EPFL" net pay > 0 during the PhD, the trace cites the scale, and
  there is no job loss before `e`. All existing tests pass; golden and example are regenerated.
- B: every trace input with a reference `source_id` in the example result has a non-empty `source_note`.
  Salary inputs show p25/median/p75 where the table has them. Contracts validate (result 1.2.0).
- C: `test_checklist.py` passes in the default suite (< 10 s added) and the report exists.
