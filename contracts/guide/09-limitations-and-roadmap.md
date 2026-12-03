# 09 — Limitations and what will change

Honest list of what the backend does **not** do yet, so the UI does not promise it. The full list of
model and data improvements, with evidence, is in [plans/backlog.md](../../plans/backlog.md).

## Not built yet (affects the UI)

| Topic | Today | Workaround for the UI |
|---|---|---|
| Accounts and login | none; profiles are stored under their id on the backend machine | keep the chosen `profile_id` in local storage |
| Raw bank exports | uploads need our category per row | demo with dataset people, or with a demo person's exported rows |
| Start without transactions (questionnaire only) | works with a header-only CSV and `as_of_date`; the twin then uses typical values of similar people; the income and rent answers are not used yet | see [03](03-profile-and-questionnaire.md#start-without-transactions-questionnaire-only) |
| PhD at a university without a published scale in the data (e.g. UNIGE, UNIBE) | the national SNSF reference (CHF 50,000/year) is used, warning `REFERENCE_FALLBACK` | show the warning text; the trace names the SNSF scale |
| Moving abroad | catalogue has `countries`, but the template is not enabled | hide it |
| Have a child, scholarship (phase 3) | listed in `contracts/event-catalog.json`, hidden by the API | nothing to do: they appear when enabled |
| Progress of long runs | the call blocks until done (up to ~15 s for 30 years) | spinner with text; prefer 10-year horizons |
| Languages | `text` sentences are English | translate in the frontend if needed |

## Known model limitations (worth one line in the UI's "about")

- The synthetic people's rents are about 1.8× typical Swiss rents and their health premiums are lower
  than real ones. Results for them are illustrative. After a move, the model carries only part of a
  person's current rent and premium level over to the new place.
- Taxes use the 2018 federal tax-burden tables (the latest available export), adjusted for wage growth.
- The job-loss risk is an upper bound (all new registrations at the unemployment office).
- Results differ by up to ~2 % between random seeds; the standard errors in the result quantify this.

## How changes reach you

- Every contract change is listed in [`contracts/CHANGELOG.md`](../CHANGELOG.md) with its version.
  - **Minor** (e.g. `1.0.0 → 1.1.0`): new optional fields or new choice types. Existing code keeps
    working; ignore unknown fields.
  - **Major**: renamed or removed fields. You are told before it is merged.
- Current versions: questionnaire, answers and profile `1.0.0`; request `1.1.0` (adds `options.compare_to` and
  `options.balances`; `1.0.0` requests are still accepted); result `1.3.0` (`1.1.0` added
  `summary.net_worth_end_mc_se`, `1.2.0` added `source_note` and the published salary percentiles, `1.3.0` goal
  readings, `conflict_lines`, `delta_vs_reference`, `cash_low`, `break_even`);
  event catalogue `1.2.0` (`1.1.0` added the phase-2 choice types, `1.2.0` the PhD salary).
- New choice types appear in `GET /catalog/events`. If the forms are generated from the catalogue, no
  frontend change is needed.
