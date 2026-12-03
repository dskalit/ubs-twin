## Reading of the numbers (written by hand after the run; nothing was tuned)

**What is fine.** Both coverage targets are met (90 %: 92.0 %, 50 %: 55.0 %, each inside its band). The
prototype in `twin/` was at 96 % / mean PIT 0.59; the new model is closer to nominal on coverage and the
same on pessimism.

**What is missed.** Only the mean PIT (0.596, band 0.45-0.55, 2.3 standard errors above 0.55). The twin is
on average CHF 1,148 too low for the cash balance after 12 months (3.6 % of the 12-month net flow). The PIT
histogram has too few users below 0.3 and too many from 0.7 to 0.9.

**Where the bias comes from (category table).** The twin's total and the real cash change differ only by
this bias, so the profile categories capture all money flows; the gap is in the levels:

1. `income_main` is CHF 942 too low (+1.3 %). The data itself contains wage growth: salary income of all 1,200
   users is 1.26 % higher in 2026 than in 2025 (`Data/synthetic-transactions.csv`, `salary_or_support`).
   A profile built from months 1-12 holds the mean of those months, and ledger mode switches wage growth
   off by definition (plan 03 §7.9). So the backtest compares a flat income with a growing one. This
   explains about 80 % of the bias and is a property of the test, not of the priors.
2. The two event categories run the other way: `unexpected_expense` is CHF 243 too high (the twin expects
   CHF 1,091 a year, the data shows CHF 848; across all 1,200 users the average year-1 total is only CHF 801)
   and `bonus` CHF 210 too high. They offset part of the income bias. Suspects, in this order:
   the log-normal size mean `exp(mu + sigma^2 / 2)` with the size cap (`size_cap_z`) applied per draw
   (plan 01 §5); the occurrence prior of plan 01 §4.3 for rare categories (a Beta prior built from peers
   pulls a quiet person's probability up). These are suspicions, not tested.
3. Stream categories (rent, groceries, utilities, insurance, ...) are within CHF 100 of the data (largest gap: retail, +92); the
   suspected 5 % upward effect of clipping at 0 (plan 01 §11 question 3) is not visible for them.

**Intervals.** The spread of the standardised errors is 0.81: the twin's intervals are about 20 % wider
than needed (the same direction as the prototype's 96 % coverage), but still inside the target band.

**Suggested next steps for the owner (not done here).** (a) Decide whether the backtest should include the
dataset's wage growth (e.g. a ledger mode that keeps the wage-growth rate of the data, 1.26 %), since the aim of the
test is to check the priors and the noise, not the macro assumption. (b) Inspect event sizes and occurrence
priors for `unexpected_expense` and `bonus` (plan 01 §4.3, §5): they are 29 % and 13 % too high even though
the streams are almost exact. (c) Log the decision in `plans/00-overview.md` (plan 06 §6 asks for it).
