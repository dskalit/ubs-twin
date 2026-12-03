# 08 — Frontend (frontend-nic): Daria's Life Path, extended with every backend capability

Status: **draft, approved by the owner's request to build it (2026-12-03)**. Owner: modelling owner (Nicola).
Design source: Daria's `frontend/FRONTEND_DESIGN.md` and `frontend/demo2/index.html` (branch `origin/frontend-life-path`,
commit b6dd9cb). Those files stay read-only for this work; `frontend-nic/` is the new home.

## 1. Scope

1. `frontend-nic/` starts from Daria's demo code (`frontend/demo2`), split into ES modules and served by Vite,
   with her markup, styles and behaviour unchanged (checked by screenshot comparison). New capabilities are
   feature modules that plug into hooks in her code (see `frontend-nic/README.md`).
2. Every feature the backend already returns, shown in the UI. Nothing the backend does not return is
   invented in the UI. Features the backend lacks are listed in `plans/09-backend-gaps.md`.
3. The twin never recommends. No "best" label on routes (open question 3 below).

Out of scope for this plan: accounts/login, the Bills screen (needs recurring-payment detection), Topsy
the mascot (UBS property; a generic fox placeholder stays until the organisers answer), backend changes.

## 2. Architecture (superseded by `frontend-nic/README.md` after the 2026-12-03 rework; kept for history)

| Layer | Where | Owner |
|---|---|---|
| Shell, routing (tabs), phone frame | `frontend-nic/src/app/` | Nicola (lead) |
| Shared API client, types, twin state (profile, catalogue, runs) | `frontend-nic/src/twin/`, `src/api/` | Nicola (lead) |
| Icons and design tokens (Daria's set, copied) | `frontend-nic/src/theme/` | Nicola (lead) |
| Feature modules, one folder each | `frontend-nic/src/features/<name>/` | one agent per folder |

Rules:
- A feature module may import from `src/api`, `src/twin`, `src/theme` and its own folder. It must not edit
  files outside its folder. If it needs a change there, it reports the change in its summary.
- Backend contract: `contracts/` (frozen per version). Result schema 1.2.0, event catalogue 1.2.0,
  profile/request/answers 1.0.0.
- Money and text come only from the backend response. Formatting follows the display rules in
  `contracts/guide/06-display-rules.md` (amounts ≥ 10k to the nearest 100, else to 10; percentages
  `<1 %` and `>99 %`).
- Results are cached in memory and in localStorage by request key (as Daria's demo does), and the app shows
  the cached value with a label when the backend is unreachable.

## 3. Feature modules and acceptance

| Module | Backend data | Acceptance |
|---|---|---|
| `profile` | `GET /profiles/dataset`, `POST /profiles/dataset/{id}`, `POST /profiles/upload`, `GET /questionnaire`, `GET /catalog/options/*` | Pick a person; see the twin card (confidence, net flow, warnings); change answers and the profile rebuilds |
| `path` | the scenario tree and `branches[].events` | Life Path map: aspects on the path, future/past states, ghost routes per open decision |
| `choices` | `GET /catalog/events` and the `params` schema | Forms generated from the catalogue; server errors (`INVALID_PARAMS`) highlight the field |
| `money` | `branches[].series`, `summary`, `text`, `comparison` | Fan chart of cash and net worth with p5–p95 band; goal chances; headline sentences |
| `uncertainty` | `uncertainty_breakdown`, `value_of_information`, `shock_splits`, `worst_decile_drivers` | "What drives the spread", "what would narrow it", "what could go wrong"; no change shown below 2 SE |
| `explain` | `expected_path` (line items), `assumptions`, `sources`, `GET /sources/{id}`, `warnings`, `confidence`, `disclaimer`, `engine_version`, `reference_data_hash` | Monthly budget by class; every line item opens its formula and sources; "About these numbers" footer |

Shared screens: tab bar (Path, Money, Explain, Twin). Bills is shown as "not in the model yet" with a
link to plan 09.

## 4. Milestones (each ends with something runnable)

- **M0 Scaffold:** app starts; `GET /health` shown in the top bar; types compile; icons render.
- **M1 Profile and one result:** pick P00001, see the twin card and one branch's headline.
- **M2 Path and choices:** build the decision tree from the catalogue, ghost routes, run, errors highlighted.
- **M3 Money and uncertainty:** fan charts, goal chances, comparisons, drivers.
- **M4 Explain:** budget, sources, assumptions, footer.
- **M5 Polish:** loading states (runs take 1–15 s), reduced motion, keyboard focus, table view of charts.

## 5. Testing

- `npm run build` and `tsc --noEmit` pass.
- Manual check against the local API (`modelling/`, port 8000) with P00001 and P00911, using the example
  scenario request in `contracts/examples/`.
- No new Python code in this plan.

## 6. Open questions (owner decides; the build proceeds without them)

1. Stack: Vite + React + TypeScript (as Daria's design doc says). Confirmed by the build request.
2. "Best fit for your goals" tag from Daria's doc: **left out** until decided, because the team overview
   says the twin never recommends.
3. Topsy the fox: placeholder until the organisers confirm UBS may use the mascot.
4. The icon set is Daria's own line drawings (her inline SVGs), not UBS assets. Using UBS's artwork would
   need permission.

## Decision log

| Date | Decision | Why |
|---|---|---|
| 2026-12-03 | Build the React app in `frontend-nic/` at the repo root; Daria's files stay as they are | Owner asked for a separate folder; her branch is the design reference |
| 2026-12-03 | React rewrite dropped. `frontend-nic/` = Daria's demo code as ES modules (Vite, no framework) plus feature modules on hooks: person, catalogue, insight, explain | Owner: the rewrite did not keep her look and quality; improve from her code instead |
| 2026-12-03 | Feature module `readings` for result 1.3.0 / request 1.1.0 (goal readings, conflict lines, break-even, `compare_to`); `runDetailed` compares with the first list by default; road-box hook for the conflict badge | The backend added these fields during the build (plan 09 §7) |
| 2026-12-03 | Cleanup (Daria): "What drives this range" cut to one answer per question (end values in one line, measurable drivers only, one worst-10 % driver, job-loss upper-bound note, no "ever below zero" when it is ~100 %); goal sheet without the filler line (goal reading and goal clashes come from `readings`, not repeated in `insight`); About: one assumptions list (folded), sources folded, raw warning text hidden | The sheets were too long to read in a demo (534 and 795 words); the same numbers appeared two or three times |
