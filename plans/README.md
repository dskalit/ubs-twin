# Plans

Every piece of code in this repository is written against an agreed plan in this folder.
An agent or a person picking up work reads `00-overview.md` first, then the plan for their part.

| File | Scope | Status |
|---|---|---|
| [00-overview.md](00-overview.md) | Goals, architecture, folders, ownership, conventions, milestones, decision log | Agreed |
| [01-profile.md](01-profile.md) | Part 1: transactions + questionnaire → personal profile (Bayesian posteriors) | Agreed |
| [02-reference-data.md](02-reference-data.md) | Part 2: reference tables, schema, sources, fallbacks, collection workflow | Agreed |
| [03-scenario-engine.md](03-scenario-engine.md) | Part 3: event templates, decision tree, Bayesian Monte Carlo, monthly state update | Agreed |
| [04-analysis-and-explainability.md](04-analysis-and-explainability.md) | Goal probabilities, confidence, uncertainty breakdown, value of information, traces | Agreed |
| [05-interfaces-and-api.md](05-interfaces-and-api.md) | Contracts, API endpoints, versioning, coordination with the frontend | Agreed |
| [06-validation-and-testing.md](06-validation-and-testing.md) | Tests, generality run, calibration backtest, Monte Carlo error, data checks | Agreed |
| [07-final-round.md](07-final-round.md) | PhD salary, checkable justifications (source locators, published salary percentiles), checklist tests, submission overview | Agreed |
| [08-frontend-nic.md](08-frontend-nic.md) | Daria's Life Path as ES modules plus feature modules (`frontend-nic/`; React dropped) | Draft |
| [09-backend-gaps.md](09-backend-gaps.md) | What the frontend design needs that the backend lacks; §7 = approved final-round items | §7 agreed, rest analysis |
| [10-demo2-data-use.md](10-demo2-data-use.md) | demo2 choice sheet: salary-offer card, budget with sources, risk lines | Agreed |
| [11-frontend-round-2.md](11-frontend-round-2.md) | Frontend round 2: Money and Range views, impact chart, yearly slots, ETF, compact text, sources | In implementation |
| [backlog.md](backlog.md) | Known limitations and possible fixes/improvements after the MVP; not agreed work | Backlog |

## Rules for working with plans

1. **No code without a plan.** If a task is not covered by a plan, write or extend the plan first and get it
   approved by the owner (see `00-overview.md` → Ownership).
2. **Plans are the source of truth.** If code and plan disagree, the plan wins until the plan is changed.
   Never silently deviate: change the plan in the same commit as the code and add a line to the
   decision log in `00-overview.md`.
3. **Contracts are frozen per version.** Files in `contracts/` change only together with a version bump,
   updated examples and an entry in `contracts/CHANGELOG.md` (see `05-interfaces-and-api.md`).
4. **Definition of done** for any task = the acceptance criteria listed in the plan section are met and the
   tests named there pass.
5. **Open questions** are listed at the end of each plan. Resolve them with the owner; do not guess.
