# Backlog: known limitations and possible improvements

Not agreed work. Each item needs a plan change and the owner's approval before code (plans/README.md).
Ordered roughly by value for the product. Source = where the issue was found.

## Model accuracy

| # | Item | Why / evidence | Possible fix | Source |
|---|---|---|---|---|
| 1 | Calibration: mean PIT 0.60 (target 0.45–0.55); intervals ~20 % too wide (sd of standardised errors 0.81) | Truth is on average CHF 1,148 above the simulated mean over 12 months; ~80 % is wage growth (1.26 %/year in the data) that ledger mode switches off by definition | Ledger mode keeps expected wage/price growth (plan 03 §7.9), then re-run calibration | M7 `validation/reports/calibration.md` |
| 2 | Event sizes too large: `unexpected_expense` +29 %, `bonus` +13 % vs. truth | Suspects: log-normal size mean with cap (plan 01 §5), Beta occurrence priors (§4.3) | Compare posterior predictive mean of event totals with held-out months; consider using the capped mean consistently | M7 calibration |
| 3 | Health insurance in the synthetic ledger is ≈ CHF 370/month for every household type (reference: ~640 single adult, ~1,650 family) | Factors 0.25–0.56; partly corrected by the partial carry-over (plan 03 §7.3) | Treat health premium per person (factor against a per-adult reference) | rent-carryover agent diagnosis |
| 4 | Synthetic rents ≈ 1.8× the reference median; only 4 of 1,200 users have realistic rent and health factors | Synthetic data not calibrated to Swiss prices (expected, plan 01 §6) | Pick demo personas with factors near 1; optional HABE-based "average Swiss person" demo ledger | factor scan 2026-12-03 |
| 5 | Carry-over exponent 0.5 and clip [0.5, 2] are placeholders | Judgement, no source | Estimate from moving households (e.g. FSO structural survey rent by income) | plan 03 §7.3 |
| 6 | Trace shows the carried-over factor from the profile's mean factor; paths use their own draw (Jensen gap < 0.3 %) | Negligible | Label as "typical" or compute the mean over draws | rent review |
| 7 | Job-loss hazard is an upper bound (all new SECO registrations) | Overstates risk | Use registrations from employment only, by age/canton | plan 04 §7.2 |
| 8 | Monte Carlo: branch medians vary 1.6–2.0 % at 2,000 paths | Shown with a standard error (plan 04 §2) | Optional "precise" mode with 10–20k paths for a final report | M7 mc_error |
| 8b | Paired median differences to the baseline vary CHF 1,000–3,000 across seeds (common random numbers help little when income differs structurally) | MC validation rule (b) fails | Show an MC standard error for `delta_vs_baseline` too (paired bootstrap or order statistics of differences); more paths for comparisons | mc-se agent |
| 8c | `buy_home`: a down-payment shortfall on some paths becomes an interest-free funding gap; investments never count as own funds | Plan-agreed simplification (03 §4.6) | Count liquid investments as own funds; finance a shortfall as a costed loan or mark those paths | p2 review |
| 8d | Result has no separate `home_value` / `mortgage` series (inside `net_worth` / `debt`) | Frontend cannot chart them separately | Add optional series (result schema minor) | p2 review |

## Reference data

| # | Item | Possible fix |
|---|---|---|
| 9 | `income_tax` is ESTV 2018 | Export 2026 from the ESTV tool |
| 10 | Health deductibles 0 / 2,500 missing; deductible is a default, not asked | Add rows; add the question to the questionnaire |
| 11 | `transport`: 22 rows marked HUMAN CHECK (sbb.ch blocked, search excerpts); no 2027 prices for Geneva, Lausanne, Biel, Zug, Chur, Sion | Manual check against the fare networks' pages |
| 12 | `property_prices`: official levels only for Zurich city and canton GE; CH-level private estimates otherwise | Cantonal statistics offices; hedonic index providers if licensable |
| 13 | `abroad`: health premium only for NL and US; net earnings are means (OECD average worker) | Fine for the MVP; medians from national statistics if needed |
| 14 | Licences unconfirmed: SECO, Pictet, OECD CC BY, Rijksoverheid; SNB is non-commercial only | Confirm before any public or commercial use |

## Product and engineering

| # | Item | Possible fix |
|---|---|---|
| 15 | No categoriser for raw bank descriptions; uploads must carry our category names | Rule-based keyword map + manual correction UI; later a classifier |
| 16 | No user accounts or authentication; profiles stored under an id | Frontend/auth layer; per-user storage |
| 17 | Default test suite takes ~90–100 s (target < 60 s) | Mark slow tests, share fixtures |
| 18 | Unused stale formula templates `context_after*` in `engine/trace.py` | Delete |
| 19 | Editable install points at the main checkout; tests in worktrees need `PYTHONPATH=<worktree>/modelling/src` | Add a `conftest.py` that puts the local `src` first |
