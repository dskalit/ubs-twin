# frontend-nic — Daria's Life Path, connected to everything the twin can do

Base: Daria's demo (`frontend/demo2/index.html`, branch `origin/frontend-life-path`), split into ES modules and
served by Vite. Her look, markup and code are kept as they are; new capabilities are added as feature modules.
Plan: [plans/08-frontend-nic.md](../plans/08-frontend-nic.md). Backend gaps: [plans/09-backend-gaps.md](../plans/09-backend-gaps.md).

## Run

1. API: `cd modelling && ../.venv/bin/uvicorn fintwin.api.app:app --port 8000`
2. App: `cd frontend-nic && npm install && npm run dev`, open http://localhost:5173
   (`?pid=P00001` opens a given person directly, skipping the person picker).
3. Build check: `npm run build`.

## Files

| File | What | Owner |
|---|---|---|
| `index.html`, `src/style.css` | Daria's markup and styles, unchanged | lead (do not edit in features) |
| `src/app.js` | Daria's script as a module, plus `hooks`, `runDetailed`, `restart` | lead |
| `src/presets.js` | choice categories and presets (`CATS`, `TPL`, `FIELDS`) | catalogue |
| `src/features/person.js` | person picker, upload, "Your twin" sheet, questionnaire answers | person |
| `src/features/catalogue.js` | every choice type of the twin (buy a home, workload, career break, …) | catalogue |
| `src/features/insight.js` | "Why this range": drivers, value of information, shocks, the twin's sentences | insight |
| `src/features/explain.js` | "Where the money goes": monthly budget, formulas, sources, assumptions | explain |
| `src/features/readings.js` | goal readings, conflicts between a choice and your goals, break-even, choice vs choice | readings |

## How a feature plugs in

`src/main.js` imports every `src/features/*.js`. A feature imports what it needs from `../app.js` and registers on `hooks`:

| Hook | Called with | Where |
|---|---|---|
| `hooks.answers()` | returns extra questionnaire answers | every profile build and cache key |
| `hooks.profile[]` | `(profile)` | after a profile loads |
| `hooks.summ[]` | `(choice)` → extra summary words | choice boxes and sheets |
| `hooks.choice[]` | `(el, choice, {without, with})` | choice sheet (event lists with and without the choice) |
| `hooks.goal[]` | `(el, goal)` | goal sheet |
| `hooks.compare[]` | `(el, {now, a, b, ca, cb})` | compare sheet |
| `hooks.about[]` | `(el)` | "About these numbers" |
| `hooks.box[]` | `(button, item)` | each box beside the road (`item.kind`: past, habit, choice, goal, cmp; `item.id`) |
| `hooks.beforeStart` | `async ()` | before the twin boots |

`runDetailed(list)` asks the twin for full answers (expected path with line items, uncertainty breakdown,
value of information; with two or more lists also a comparison with the first one, or with `{compareTo: i}`)
for a list of event lists; results are shared, so two features asking the same thing
send one request.

## Rules for the look

Use Daria's classes (`.plain`, `.opt`, `.outc`, `table.sb`, `.fig`, `.note`, `.para`, `h4`, `.btn`, `.btn.pri`)
and her icons (`icon(name)`; new icons in the same 40×40 line style). One red accent, no shadows, no emojis.
Numbers only from the twin. The twin never recommends: no "best", "recommended" or "better" for a choice.
