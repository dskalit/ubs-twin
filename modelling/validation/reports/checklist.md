---
noteId: "40ed6e70ef6a11f18b500b58daed47eb"
tags: []

---

# Technical-validation checklist: evidence for judges

## What this page is

The judges' checklist (`evaluation/technical-validation.md`) lists what a financial twin should get right. For each item we wrote an automated test that runs the real engine (the same code the web app calls) and fails if the item is violated. All tests are in `modelling/tests/test_checklist.py`, run with the normal test suite (`python -m pytest -q` in `modelling/`, about 5 seconds for this file), and each test's description quotes the checklist item it covers.

Result: **27 tests, all pass; 1 item is not applicable by design (multiple currencies); no failures and no expected failures.**

Most tests use a hand-made person (employed, 30, Lausanne) so that the right answer is known in advance; some use the synthetic user P00001 from the provided data. Where a check needs an extreme situation (interest rate zero, negative market return) the test sets that value on the compiled scenario inside the test; the model code is not changed.

## Item by item

| Checklist item | How we check it | Test (`test_checklist.py`) | Result |
|---|---|---|---|
| 1. Same inputs give the same results | The same request and seed are run twice: identical engine output and identical result document; a different seed gives a different result | `test_s1_same_request_and_seed_reproduce_the_same_results` | pass |
| 1. Same inputs give the same results (full path) | Two separate API applications with empty caches answer the same request; the response bytes are identical | `test_s1_the_full_api_path_returns_identical_bytes` | pass |
| 1. Seeds, horizon, currency, units visible | The result records seed, number of simulated futures, start month, horizon, percentiles; the contract states "nominal CHF"; units are in field names | `test_s1_seed_horizon_currency_and_units_are_visible` | pass |
| 2. Opening cash + flows = closing cash | On every simulated future, every month and every branch (and on the expected path): change in cash = inflow - outflow + unfunded spending - saving + interest, to 1e-7 CHF. Two different people, a 3-branch tree | `test_s2_cash_identity_on_every_path_and_month` (2 cases) | pass |
| 2. Worked example (opening + income - expenses = closing) | Month-0 closing cash recomputed by hand from the line items of the expected path | `test_s2_checklist_example_opening_plus_income_minus_expenses` | pass |
| 3. Net worth = assets - liabilities | cash + investments + home value - debt equals net worth on every future and month, also for a branch that buys a home | `test_s3_net_worth_is_assets_minus_liabilities` | pass |
| 3. A cash-to-investment transfer does not reduce net worth | CHF 500 a month moved into investments: spending unchanged, cash -500, net worth moves only by that month's market return | `test_s3_cash_to_investment_transfer_does_not_reduce_net_worth` | pass |
| 3. Loan principal repayment reduces cash and debt; interest is an expense | CHF 12,000 loan at 6 %: the payment leaves cash, debt falls by payment minus interest, and against the same person without the loan net worth differs by the opening loan plus accrued interest only | `test_s3_loan_principal_repayment_reduces_cash_and_debt_interest_is_the_expense` | pass |
| 3. Same, for a mortgage | The amortisation item equals the fall of debt; mortgage interest is a separate cost item | `test_s3_home_amortisation_reduces_cash_and_debt_interest_is_an_expense` | pass |
| 4. Scenario isolation | Changing the number of rooms of a move changes rent from the move month only; groceries and every other item, rent before the move, and sibling branches are unchanged | `test_s4_changing_one_parameter_changes_only_the_expected_outputs` | pass |
| 4. Interactions of combined interventions | A branch with both a move and a leisure cut has the rent of the first and the leisure of the second; its effect on net worth is the sum of the two single effects (within CHF 50) | `test_s4_combined_interventions_are_the_sum_of_their_parts` | pass |
| 5. Zero income | Income cut by 100 %: income is exactly 0, cash turns negative, a funding gap and the warning `CREDIT_LIMIT_REACHED` appear, net worth falls | `test_s5_zero_income_makes_the_liquidity_effect_visible` | pass |
| 5. Zero interest rate | Savings, overdraft, loan and return rates set to 0 with floating-point errors raised as exceptions: all results finite, interest exactly 0, loan amortises linearly | `test_s5_zero_interest_rates_do_not_break_anything` | pass |
| 5. Negative investment return | Return of -30 % a year without randomness: investments follow the exact decay, cash untouched, net worth lower by exactly the portfolio loss | `test_s5_negative_investment_return_lowers_the_portfolio_consistently` | pass |
| 5. Higher tuition | Same studies with the higher foreign fee: tuition is never lower in any month, higher in total, net worth lower | `test_s5_higher_tuition_never_lowers_education_costs` | pass |
| 5. Loan paid off | Debt never below 0; last payment capped at what is owed (also when the payment exceeds the balance); total paid = principal + interest | `test_s5_a_loan_that_is_paid_off_never_goes_negative` (2 cases) | pass |
| 5. Missing input | A job without an occupation is rejected with a message naming the missing field; a profile without home answers carries `ASSUMPTION` warnings, and the result lists defaults with a quality label | `test_s5_missing_input_asks_for_clarification_or_gets_a_labelled_assumption` | pass |
| 5. Negative cash | A person who spends more than they earn: `CREDIT_LIMIT_REACHED`, a funding gap counted as debt, the probability of negative cash reported and named in the headline; an unaffordable home is flagged "infeasible" | `test_s5_negative_cash_is_flagged_as_a_funding_gap` | pass |
| 5. Multiple currencies | The twin works in CHF only, so there is no exchange rate to apply. A ledger in another currency is rejected (profile builder and API, error 422 `PROFILE_INPUT_ERROR`) | `test_s5_multiple_currencies_not_applicable_other_currencies_are_rejected` | not applicable (rejection tested, pass) |
| 5. Time-step change | The "year" output equals the "month" output at the year-end months and the last month, for every quantile and balance; a loan without payments grows by exactly the annual rate in 12 monthly steps | `test_s5_time_step_yearly_points_equal_the_monthly_series` | pass |
| 6. Gross vs net, no double-counted tax or social contributions | Net pay of a CHF 100,000 job recomputed by hand from the rates in the trace (social contributions) and the reference tax table; matches within 1 %, and net + social + tax = gross once | `test_s6_net_pay_is_below_gross_and_tax_and_social_are_not_double_counted` | pass |
| 6. Inflation applied consistently | Rent, health insurance, groceries and transport all grow with the same price index; a user amount marked "not indexed" stays flat, an indexed one follows the index | `test_s6_inflation_is_applied_consistently_to_indexed_items` | pass |
| 6. Transfers are not consumption | Saving is a balance flow, not a cost: spending is identical with and without saving, the saved money reappears as investments | `test_s6_cash_to_investment_transfer_is_not_consumption` | pass |
| 6. Loan payments vs principal repayment | Covered by the two item-3 tests above: the full payment is a cash outflow, only the principal part reduces debt | (see item 3) | pass |
| 6. Asset snapshots vs transaction histories | Not a separate test here: the calibration backtest asserts for every user that the starting cash is the observed closing balance, not a sum of flows (see `calibration.md`, method step 2) | (calibration backtest) | covered elsewhere |
| 6. Synthetic data labelled | Profiles built from the provided data have `source = dataset`, uploads `upload`; every result carries the disclaimer "not forecasts or financial advice"; the README states the data are synthetic | `test_s6_synthetic_data_is_labelled_as_such` | pass |
| 7. Percentiles, sample counts, seeds | The result records number of futures, seed and the percentile list. Each shown percentile equals the percentile of the end net worth over the simulated futures, recomputed independently; values are ordered; the sampling error of the median is shown; the text speaks of "simulated futures" | `test_s7_percentiles_sample_counts_and_seeds_are_recorded` | pass |

Sections 8 (AI, game and agent validation) and 9 (evidence for judges) are not covered by this page; section 9 is a list of things to show, not a test.

## Larger validation runs

These three reports are generated by scripts in `modelling/validation/` and are committed next to this page.

- [generality.md](generality.md): builds the profile of all 1,200 synthetic users and runs a standard decision tree for 100 of them. Verdict PASS: no errors, no invalid results, no NaN, and no violation of the cash identity (largest deviation CHF 3e-10).
- [calibration.md](calibration.md): for 200 users, predicts the next 12 months of cash from the first 12 months and compares with what the data later shows. Verdict TARGET MISSED on one of three measures: the 90 % and 50 % intervals are well calibrated (92 % and 55 % coverage) but the twin is somewhat pessimistic (mean position of the truth 0.60 instead of 0.50). Nothing was tuned; the report gives the diagnosis.
- [mc_error.md](mc_error.md): how much the answers change with the random seed. Verdict PASS: the standard error shown with each median is accurate (ratio 0.87 to 1.12), and goal probabilities lie within two standard errors of a 20,000-future run. The seed-to-seed spread of the paired difference to the baseline is reported and is larger than the allowed range for three branches (not blocking).

## Honest limits

- These tests show that the model keeps its own accounting rules and responds in the right direction to changes. They do not show that its predictions are right; that is what the calibration report is for.
- The goal lines in the result read "Chance of reaching ...: 93 %". The headline and the disclaimer say these are simulated futures under stated assumptions, but the goal line itself does not repeat "simulated".
