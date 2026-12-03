# 06 — Display rules and chart suggestions

The challenge is also judged on **responsible design**. These rules come from
[plans/05-interfaces-and-api.md](../../plans/05-interfaces-and-api.md) §4 and plan 04. The backend
assumes the UI follows them.

## Must

1. **Always show the disclaimer** (`result.disclaimer`) on every result screen: "Simulations under stated
   assumptions, not forecasts or financial advice."
2. **Ranges, not single numbers.** Every future amount is shown with its range (at least p5–p95, ideally
   also p25–p75). Never show only the median as "you will have CHF X".
3. **Probabilities as whole percent at most**, never with decimals. The backend never says exactly 0 % or
   100 %; when you format a probability yourself, show `< 1 %` below 0.005 and `> 99 %` above 0.995.
4. **Don't show more precision than the simulation has.** End net-worth values come with
   `summary.net_worth_end_mc_se`; round to that scale (e.g. SE ≈ CHF 1,800 → round to the thousand).
   Simple rule for other amounts: ≥ 10,000 → round to 100, else to 10. The sentences in `text` already
   follow these rules.
5. **The expected path is an explanation, not a prediction.** Label it "how the money flows in a typical
   case (explanation)", never "most likely future".
6. **"Where does this come from?"** for every amount that has a trace: formula + inputs + source
   citations **with a link to the original publication** (`url`), its quality badge and the required
   attribution (see [05 → Sources](05-reading-the-result.md#sources-linking-every-number-to-the-original-publication)).
   Also list all `result.sources[]` in a "Sources" section on the result page.
7. **Show `assumptions[]`** under "Assumptions to check", with each item's `value`, `unit` and `used_in`.
   Highlight `quality: "placeholder"` (judgement, no source) and `"estimate"`.
8. **Show branch `status` and `messages`**: an `infeasible` branch needs a visible explanation.
9. **Show `warnings[]`** near the branch they belong to (`branch_id`), in plain words. Codes you will
   commonly see:

| Code | Meaning for the user |
|---|---|
| `CREDIT_LIMIT_REACHED` | In many futures the account hits the overdraft limit (CHF 10,000). Beyond it, missing money is counted as a "funding gap" (debt). Frequent for students who spend more than they earn |
| `REFERENCE_FALLBACK` | No statistic for this exact place or group: a broader one was used (e.g. canton instead of city) |
| `REFERENCE_MISSING` | No statistic at all: the person's own amount or a neutral factor was used |
| `NO_JOB_AFTER_STUDIES` | Studies end without a following job in this scenario |
| `DEGREE_ASSUMED` | A graduate job without a known degree: an average over all degrees was used |
| `FACTOR_DEFAULTED` | Typical level used instead of the person's own (no reference at today's place) |
| `NO_ACTIVE_JOB` | workload change or career break without a job to apply it to |
| `DOWN_PAYMENT_CASH_SHORT` | in more than 5 % of futures, cash for the down payment is not there |
| `HOME_PRICE_FAR_FROM_REFERENCE` | the home price is far from typical prices per m² there |
| `PLANNED_CHANGE_IGNORED` | a planned spending change from the questionnaire could not be applied |
| `RECURRING_TARGET_MISSING` | a "change a regular amount" choice targets a category the person does not have |
| `SPREAD_NOT_SOURCED` | the spread of a value is a model assumption, not from a source |

   Unknown codes: show the `message`; it is always readable.

10. **Goal wording: "chance", never "reached" or "not reached".** A goal is a probability over simulated
    futures, not an event that happened. Show `goals[].probability` as "chance 62 %" and the gap
    `median_gap_chf` as a statement about the typical future: "In a typical future you are CHF 3,200 short
    of CHF 12,800 in 2029-12" (positive gap) or "about CHF 5,000 above" (negative gap), together with the range
    of `liquid_at_target` (p5–p95). `month_median_reaches_target` reads "a typical future is at the target from
    2028-02", and `null` means "a typical future does not get there within the simulated period".
11. **Conflict lines** (`text.conflict_lines[]`) are shown as they are, next to the goal lines of the same
    branch, with a neutral warning style (not an error): they say "this choice makes that goal clearly less
    likely compared with the baseline (or with the branch the user chose to compare with)". Do not build them
    yourself from `goal_probability_differences`: the backend already applies the 15-point and 2-standard-error
    rules. Show nothing when the list is empty. Use `mc_standard_error` of a goal difference only to avoid
    over-reading small differences (below about 2 standard errors is noise).

## Should

- Show the **confidence** of the profile ("How well your twin knows you: 82 %") and the
  `habits_share_by_branch` per scenario. Avoid words like "accuracy".
- Explain the baseline: "Nothing changes" = the person continues as today.
- Use **today's money** (`net_worth_end_real`) at least as a toggle for long horizons.
- Keep the wording neutral: "in 17 % of simulated futures", not "you will probably".

## Charts

| Question the user asks | Chart | Data |
|---|---|---|
| How does my account develop? | Fan chart: p50 line, p25–p75 band, p5–p95 lighter band; x = `series.months`; choice markers at `events[].start_month` | `series.cash` |
| How do my options compare? | Same fan chart with one colour per branch (max. 3–4 at once, with a selector) **or** small multiples per branch | `series.net_worth` |
| Where do I end up? | Horizontal range bars per branch (p5–p95, p25–p75, p50 tick); baseline as a reference line | `summary.net_worth_end` |
| Will I reach my goal? | Percent per branch and goal (bar or simple table) | `summary.goals[].probability` |
| Where does my money go per month? | Stacked bars per branch at a chosen point in time, grouped by `class` | `expected_path.line_items[].values` |
| What drives the uncertainty? | Horizontal bars of `share` | `uncertainty_breakdown.sources` |
| What if I lose my job? | Two numbers side by side, with/without | `shock_splits` |

Chart tips:

- One y-axis per chart; CHF with thousands separators (`CHF 12,300`); negative cash below a visible zero
  line.
- Colour follows the branch (the baseline always the same neutral grey), not its rank.
- Bands must not hide each other: with several branches, show only p25–p75 or use small multiples.
- Tooltip on hover: month, p50 and the range in plain words ("half of the futures above CHF 45,000").
- Offer a table view of the same numbers (accessibility).
