# 11 — Frontend round 2: merge, then views, impact chart, yearly slots, ETF, compact text

Status: **in implementation (2026-12-04, Nicola's go)**. Builds on plan 08 (`frontend-nic/`). §2 steps 2–3
(engine 0.1.1 to `main`) are not done yet; §4 started anyway on Nicola's request, R7 uses the API as it is.
Backend gaps stay in plan 09. Nothing here changes `contracts/`.

## 1. Where things stand

| Branch | What it holds | Status |
|---|---|---|
| `feat/frontend-nic` | **the combined frontend**: `frontend-nic/` = Daria's demo2 as ES modules + features person, catalogue, insight, explain, readings (c01daf6, b9078ce) + Daria's cleanup (calmer sheets, goal clashes and readings shown once, About folded; e54ab2f, d9a0190), merged by PR #1 (4535df7, 2026-12-04) | pushed, builds |
| `frontend-nic-cleanup` (Daria) | merged into `feat/frontend-nic` by PR #1 | can be deleted |
| `frontend-life-path` (Daria) | c436b30: **engine 0.1.1**, a known salary offer keeps the job's pay progression (`events/start_job.py`, `engine/trace.py`, tests, golden, plans 00, 03, 07-demo2-data-use, README); demo2 shows the twin's explanations | pushed, not on `main`; does not contain the current `main` |
| `main` | backend up to result 1.3.0 / request 1.1.0 (97fadcb) | |

## 2. Merge first (before any code of this plan)

1. ~~Combined frontend~~ **done**: PR #1 merged `frontend-nic-cleanup` into `feat/frontend-nic` (4535df7). Work
   continues on `feat/frontend-nic`.
2. **Engine 0.1.1 to `main`** through a pull request from `frontend-life-path` (backend files only, see §1), with the
   backend tests passing (`modelling/tests`, golden file). Expected conflict: `plans/README.md` and
   `plans/00-overview.md` (both edited on `main` too). The demo2 changes in the same commit are not needed in
   `frontend-nic/`; their one new idea (salary offer: show the range before → after) moves into R7.
3. Merge `main` into the combined frontend branch, restart the API (engine 0.1.1, cached results are recomputed
   because the engine version is in the cache key), run the screenshot check of §6.
4. Only then start §4. Open: who does 2 and 3 (agree in chat).

## 3. Changes

### R1 — One "+ add" per year; the month is chosen in the form
- The road shows one dashed "+ add" box per year 2027–2036 (today: 9 boxes at fixed fractional years, `SLOTS` in
  `app.js`), on alternating sides, skipped only where it would overlap.
- Tapping it opens the add sheet for that year; the form's "Starts" select (already in Daria's form) is pre-set to
  the first month of that year (for 2027: January 2027 = offset 0) and can be changed to any month.
- Several choices in one year are fine: boxes already move down to avoid overlaps. Life events, workload changes
  and career breaks stack; one choice per other category stays (that is a scenario rule, not a layout limit).
- Done when: a master's in Sep 2027 and a side job in Mar 2027 both sit in 2027 at their months; every year has a
  "+ add" unless the road is full there.

### R2 — ETF savings plan shows what the twin actually invests
Diagnosis (API, 2026-12-03): the twin only moves money into investments from cash above the emergency buffer
(`invest_monthly`, guide 04). For P00911 cash stays at the CHF −25,600 credit limit for all ten years, so nothing is
invested; Daria's chart still draws "paid in" rising to CHF 35,700, which looks like a bug. For P00002 (cash about
CHF 47,000) CHF 300 a month grows to about CHF 48,800 against CHF 35,700 paid in, as expected.
- The chart shows "moved into investments" from the twin (investments with the plan minus without it) instead of
  an assumed CHF amount × months, and the value with its 90 % band.
- When the twin invests nothing or much less than planned, one sentence says why ("Your cash stays below your
  buffer, so the twin doesn't invest. It starts once you have more than CHF … in cash.").
- The investment style (Safe, Balanced, Growth) and the source of its returns are named in one line.
- **Return assumption (open question 1):** recommended to keep the twin's sourced long-run Swiss returns with their
  spread. A flat 5 % a year would be an unsourced number (CLAUDE.md: never invent reference values) and would hide
  the range; if wanted, it is a backend change (config value listed in `assumptions` with quality `placeholder`),
  planned in plan 09, not in the frontend.

### R3 — Compact explanations
Rules for every sheet and view (Daria's cleanup applied everywhere):
- A block inside a choice, goal or compare card: at most one sentence and one link.
- A detail view: one answer per question, each number once, the twin's long sentences only where nothing else says
  it; at most about 150 words before the first fold; everything else folded under an `.opt`.
- Done when: the choice card of the demo choices is under 120 words without folds; "What drives this range" under
  250 words (was 534 and 795 before Daria's cleanup); measured with `innerText` in the screenshot run.

### R4 — Sources visible where the numbers are
Diagnosis: almost every budget line already carries a source (master's at UZH for P00911: tuition 2 sources, rent 1,
health insurance 2, groceries 1, …; only the funding gap has none, it is a model setting). They are three taps deep.
- Each line in the budget shows its main source in one short line (provider and year, e.g. "FSO rents 2022–24") and
  the origin ("from your transactions", "official statistics", "your input", "model setting").
- Tap the line for the formula and all inputs (as today); "About this source" as today.
- Choice costs (tuition, rent after a move, mortgage, salary) show the source in the choice card's one-line summary
  where it fits.

### R5 — Money and Range as separate views
- A bottom tab bar **Path · Money · Range** (Daria's design doc §3.2 has a tab bar: Path, Money, Bills, Twin; Bills
  waits for the backend, Twin stays behind the name in the top bar).
- **Money** view (from `explain`): the monthly budget with inline sources (R4), year chips, line → formula and
  inputs, assumptions; for the selected scenario.
- **Range** view (from `insight` and `readings`): net worth by the end, what drives the spread, what would make it
  clearer (with the salary-offer input, R7), what could go wrong, goal readings and goal clashes.
- Both views have the same scenario selector at the top: "Your path now", "With <choice>" for each choice on the
  path or saved, and "Compare two".
- The choice card keeps Daria's plain sentence, the impact chart (R6), the goal clash line if any, and two links
  "Money" and "Range" that open the view with that choice selected. The long blocks leave the card.

### R6 — Impact chart in the choice card
- A small chart (Daria's `chart()`, 330 × 150) of net worth: the current path as a grey dashed line ("Now"), the
  path with the choice in ink, the 90 % band of the choice light, a marker at the choice's start month, and the
  break-even month if the twin gives one (`summary.break_even`).
- Under it one line: "By Dec 2036: typically CHF X higher/lower than now" (her `plain()` numbers), no new request
  (the card already runs with and without the choice).
- Readout on hover/drag as in her compare chart.

### R7 — Salary offer: range before → after
From Daria's demo2 (c436b30): in the Range view, a salary-offer input on a job choice reruns the twin and shows the
net-worth range before and after the offer is known (value of information made concrete). Needs engine 0.1.1 (§2).

### R8 — Every source is one tap from its document (added 2026-12-04)
Diagnosis (2026-12-04): the document links exist only in the folded list under "About these numbers" and two taps
deep in a Money line's detail sheet. The short labels people see ("UZH fees 2026" under a budget line, "Costs from"
in the choice card, "from Pictet …" in the ETF card) are plain text. Backend checked, no fix needed: all 99 sources
in `reference-data/sources.csv` have a URL (except `placeholder`); all 25 source ids in an example result resolve with
`GET /sources/{id}`; inputs without a source are the person's own values (profile, answers) or model settings
(credit limit, carry-over exponents), labelled as such.
- One shared **source sheet** (`openSource(id, note)` in `app.js`): provider, title, period, "Where to find it"
  (the twin's `source_note` for that number, if given), licence/attribution, and a button **Open the document**
  (the source URL, new tab).
- Every short source label becomes a link to that sheet: under each Money line, in the card's "Costs from" line,
  in the ETF style line.
- Money and Range views end with one line "**N sources behind these numbers**" that opens a list sheet; each entry
  opens its source sheet. About keeps its list, each entry opening the source sheet too.
- Done when: from the Money view, the document of any sourced number is reached in two taps.
- Work: lead (`app.js`, `explain.js`); small, no agents.

### R9 — "What do you want?" starts with one goal (added 2026-12-04)
Today the survey's last step lists three preset goals as checkboxes (Emergency savings and New laptop ticked,
Travel not). Instead:
- The step shows only **Emergency savings** (from the bank profile when the profile has a goal, as today), with
  its amount and year.
- Below it a **"+ Add a goal"** button opens a small form inside the survey (no sheet, the survey covers the app):
  preset chips New laptop, Travel, Car, Something else; name, amount, year, "save and keep" or "save then buy";
  "Add". Each added goal appears as its own box with amount, year and a remove link. Any number of goals.
- The app starts with Emergency savings only (New laptop and Travel are no longer pre-set goals; they stay as
  presets in the add form and in the goal sheet on the path).
- Skip keeps Emergency savings only.
- Work: lead (`app.js`, `style.css`).

### R10 — Studies: income while studying, and a job after (approved 2026-12-04)
Diagnosis (Yara P00434, bachelor at UNIGE from Sep 2027, 6 semesters; expected path, CHF a month):

| | without | keep current income (app default) | no income | fixed CHF 1,000 |
|---|---|---|---|---|
| 2028 income | 4,182 + 143 unemployment benefit | **4,381** (full pay, no job-loss risk) | 0, funding gap 1,341 | 1,017 |
| 2031 (after) income | 4,304 | 4,532 | **0 for good** | **0 for good** |
| net worth Dec 2036 | 73k | **78k (higher than not studying)** | −422k | −386k |

1. The app's studies presets send no `side_income_mode`, so the twin keeps the full current income while
   studying full time. Student mode also turns off the job-loss risk, so studying looks free or even pays.
2. With "no income" or "fixed", the current income is removed for good; nothing comes back after the degree
   unless a job is added. The degree raises pay only through a `start_job` after it (graduate salary by degree,
   field and years after graduation: `salaries_graduates.csv`, sourced).
3. So the impact charts are flat because the default is "keep everything"; the real trade-off is never shown.

Proposal:
- **Form, "While studying"** (bachelor, master; PhD as today): *Stop working* · *Side job, CHF … a month*
  · *Reduce my job to …%* (a `change_workload` at the start) · *Keep my full income* (labelled "only if you study
  part-time"). Default: side job. The amount needs a sourced default: add students' earnings from FSO SSEE 2024
  (source `fso_ssee_2024`, already in the registry) to the reference data (plan 02 workflow); until then the
  field starts empty and must be filled.
- **Form, "After the degree"**: *A graduate job in …* (city, default the university city; `start_job` with
  occupation `graduate` at the end month, salary from the twin's graduate table) · *Back to my current job* ·
  *Nothing planned yet*. Default: graduate job. The card says which.
- **Backend (small, modelling owner)**: with `keep_current` the job-loss risk stays on (the income is still a job);
  test with the golden file. Separate commit, contracts unchanged.

### R11 — Impact chart shows the change, not two near-equal lines (approved 2026-12-04)
- The card's chart plots **with minus without** (median net worth, CHF) around a zero line: red below, ink
  above, start and break-even markers, "By Dec 2036: +CHF X" at the end. The scale fits the difference, so a
  CHF 14,000 gain on a CHF 200,000 path is visible.
- One line under it from `delta_vs_reference.p_better_than_reference`: "Better off by 2036 in N of 10 futures."
- The two-line chart with the bands moves to the Range view ("Net worth by Dec 2036").
- No band on the difference: the twin gives no paired quantiles per month. If wanted, backend addition
  (plan 09): paired difference quantiles per month in `delta_vs_reference`.

### R12 — Why a choice changes the outcome (approved and built 2026-12-04)
Today the card says *what* happens (net worth higher or lower by a date, the chart) but not *why*. Proposal:
- **"What changes", at most three lines in the card**, from the twin's expected path with and without the choice
  (same cached answer): the biggest monthly differences per phase, e.g. "While studying (2028): income −CHF 3,400
  a month, tuition +CHF 80 · After the degree (2031): income +CHF 600 a month". Phases come from the choice's own
  events (start, end of studies, start of the job after). Each amount is tappable into the Money view for that
  year.
- **Phases on the impact chart**: the study period shaded light grey with a small label, so the dip and the
  recovery line up with the words.
- **"How the twin models this"** folded under the card: the event's `effects` list from the twin's event catalogue
  (`contracts/event-catalog.json`), in plain words; no new numbers.
- Work: lead, after R10 and R11 (same file).

### R13 — Views analyse a chosen set of events together (approved 2026-12-04)
Today Money and Range take one scenario (your path now, one choice, or compare two). Instead:
- The chips at the top become **toggles, one per choice** (on the path or saved). Default: the choices on the
  path. "Pick the choices to look at together."
- Two columns: **Without them** = the path without the selected choices; **With them** = the same plus all selected
  choices, in one run of the twin (their effects add up the way the twin combines them, not by summing results).
  With the default selection this is "you as today" against "your whole path"; with one choice selected it is
  today's single-choice view.
- Choices that take the same place (one per category, except life events, workload and career breaks): selecting
  one swaps out the other, with a one-line note.
- "Compare two" stays on the path (compare bar and sheet), not in the views.
- Both views use the same selection; the choice card's links open the view with that one choice selected.
- Work: lead (`scenarios()`/`renderView` in `app.js`), small changes in `explain.js` and `insight.js` (labels);
  after R10 and R11 are merged (same files).
- **Chart at the top of both views (approved):** net worth *with them minus without them* (median, CHF) over
  2027–2036 around a zero line (as R11), each selected choice marked on the timeline at its start month (its icon
  and short name; a study period shaded until it ends), break-even marked. Tap or drag a month: the Money view's
  year follows.

### R13b — Using the views to compare events (approved and built 2026-12-04)
- **Together | Each on its own** switch under the toggles. *Together*: one line, the combined effect (as above).
  *Each on its own*: one difference line per selected choice, each against the same "without" (ink, red, grey
  dashed; at most three), plus the combined line thin. Shows which choice drives the change and whether they
  interact (the combined line is not the sum of the others).
- In *Each on its own*, choices that cannot be on the path together (two masters, two jobs) may be selected side
  by side: that is how alternatives are compared. *Together* swaps them as in R13.
- **One summary table** under the chart, one row per selected choice and one for all together: change in net
  worth by Dec 2036, break-even month, "better off in N of 10 futures", the goal whose chance moves most. Rows in
  timeline order, never ranked (the twin does not recommend).
- Money view in *Each on its own*: one column per choice (at most three), as the compare columns today.
- Cost: one request with up to five branches (cached), as compare does today.

### R14 — A purchase goal spends its money, so later goals feel it (approved and built 2026-12-04)
**Bug seen by Nicola:** house goal in 2032, then a car goal (CHF 20k, 2028): the house's chance does not drop.
**Cause:** the twin reads every goal as "cash and investments ≥ target at the month" (`analysis/goals.py`); it
never spends the money. The app spends a "save then buy" goal only after the user presses "Place on my path"
(a `one_off` out the month after). Unplaced, the car is a reading only, so it cannot touch the house.
Proposal (frontend only, no engine change):
- **A "save then buy" goal is on the path from the moment it is saved** (goal form, survey step 2, presets):
  `placed = placeAt(g)`, i.e. a `one_off` expense the month after its date. Its own chance is still read at its
  date, before the money leaves, so buying it does not lower its own chance; every later goal and the net worth
  after it carry the cost. Changing the date or amount moves the expense with it.
- **The goal keeps showing its chance** ("In reach · 64 %" / "Not in reach yet · 12 %") instead of "On your
  path · Jan 2029"; the box beside the road stays as today.
- **Goal sheet:** "Place on my path" goes. In its place "What buying it costs your other goals": House 55 % →
  41 % (one run without the purchase, cached), and **"Don't buy it (keep as a target only)"**, which takes the
  expense off the path as "Take off my path" does today; "Buy it after all" puts it back.
- **Toast on save:** "Car saved: CHF 20,000 spent in Jan 2029. House 55 % → 41 %." (as after placing today).
- **Order matters:** a purchase after another goal's date does not change that goal (car in 2033 leaves the
  house in 2032 as it is), as expected.
- **Known simplification:** the expense is paid in every simulated future, also in those where the money isn't
  there (cash goes below zero, which the twin covers as a funding gap / credit as for any one-off). Buying only
  where it is affordable would need an engine change ("conditional purchase": skip the `one_off` on paths where
  liquid < amount), a later backend item (plan 09), not in this fix.
- "Save and keep" goals (emergency fund) are unchanged: the money stays, so they never lower other goals.
- Work: lead, `app.js` (goal form, survey step 2, `goalState`, `openGoal`); one screenshot test with Yara
  (house 2032 + car 2028 → house chance drops; car in 2033 → house unchanged).

## 4. Work split (why not one agent per change)

R3, R4, R5 and R7 touch the same two features (`explain`, `insight` + `readings`); one agent per change would edit
the same files at the same time. Split by file instead:

| Step | Who | What | Files |
|---|---|---|---|
| 0 | Daria, Nicola | §2 merge | git |
| 1 | lead (Claude, reviewed by Nicola) | tab bar and view shell (`hooks.view`: register a view with a title, an icon and `render(el, scenario)`), scenario selector, R1, R2, R6 | `app.js`, `style.css`, `index.html`, README |
| 2a | agent A | Money view: R5 (Money), R3, R4 | `features/explain.*` |
| 2b | agent B | Range view: R5 (Range), R3, R7, goal readings moved from the card | `features/insight.*`, `features/readings.*` |
| 3 | lead | review every screen with screenshots against Daria's, word counts, commit | — |

Step 1 comes first so that 2a and 2b plug into a fixed shell and never edit shared files.

## 5. Not in this plan

Bills tab (needs recurring-payment detection, plan 09 G8), time passing (G3), uncertain outcome branches (G2),
a flat 5 % return (open question 1), React.

## 6. Testing

- `npm run build` passes; no console errors in the screenshot runs (`shoot.mjs`, headless Chrome).
- Screens checked at 390 px: start, path, add sheet with the yearly "+", form with month, choice card with impact
  chart, Money view, Range view, compare, About; for P00911 (no cash) and P00002 (cash).
- ETF: P00911 says why nothing is invested; P00002 shows the invested value above "moved into investments".
- Word counts of R3 met.

## 7. Open questions

1. ETF return: keep the twin's sourced returns (recommended) or add a flat 5 % to the backend as a labelled assumption?
2. ~~Which branch stays~~ resolved: `feat/frontend-nic` (PR #1).
3. Tab names: "Money" and "Range", or "Money" and "Why"?
4. Should the impact chart (R6) also show cash, or net worth only?

Defaults used for the build (change if decided otherwise): 1 sourced returns, no flat 5 %; 3 "Money" and "Range";
4 net worth only.

## Decision log

| Date | Decision | Why |
|---|---|---|
| 2026-12-04 | Started §4 before §2 steps 2–3; shell (tab bar, `hooks.views`, `scenarios()`, scenario chips, card links) built by the lead; Money, Range and path work (R1, R2, R6) done in parallel by three agents on separate files | Nicola asked to implement now with agents; the file split of §4 keeps them apart |
| 2026-12-04 | R8 approved by Nicola and built: shared source sheet and list (`openSource`, `openSources` in `app.js`), labels tappable in the Money view, line sheet, card, ETF line, assumptions, About; views end with "N sources behind these numbers"; no backend change (registry and result checked) | Sources were in the data but two folds deep |
| 2026-12-04 | R9 approved by Nicola and built: the survey starts with Emergency savings only, "+ Add a goal" form inside the survey, goals removable; New laptop and Travel no longer pre-set | A demo person starts with the one goal the bank profile gives; the rest is the user's |
| 2026-12-04 | R10 and R11 approved. Side-job amount: the field starts empty until the SSEE 2024 student earnings are in the reference data (prepared in parallel, plan 02 workflow). Backend fix (job-loss risk under `keep_current`) skipped: with the new default (side job) it barely changes the result | Nicola's decisions |
| 2026-12-04 | R13 built: choice toggles in Money and Range (default: the choices on the path, follows the path until the user picks), "without them" vs "with them" in one run, a picked choice takes the place of the one in its slot, difference chart with each choice on the timeline and the study period shaded, tap a month to set the Money year; "Compare two" kept only when opened from the compare sheet | Nicola's request |
| 2026-12-04 | R13b approved and built: Together / Each on its own (2–3 choices, alternatives from one slot allowed side by side, "all together" line only when they can be combined), one row per choice with change by Dec 2036, break-even, better off in N of 10, the goal that moves most (only beyond twice the simulation error); Range and goals per choice | Nicola's request |
| 2026-12-04 | R13b after Nicola's review: the base case stays visible in "each on its own" (dashed zero line, first table row with its net worth, absolute net worth per choice with the change below); picking an alternative from the same slot in "together" switches to side by side instead of swapping | "The base case should remain as a comparison"; masters in two cities must be comparable |
| 2026-12-04 | Sources fix (R4): the graduate salary after a degree was used and sourced (FSO EHA 1 and 5 years after graduation) but not visible: the card now also says "Pay from: FSO graduate salaries 2025"; short labels know graduate and doctoral salaries; a line built on the person's own CHF amounts says "from your transactions" instead of the first sourced risk input (was "SECO unemployment" under the salary) | Nicola couldn't find the data behind the pay after the master's |
| 2026-12-04 | Open questions 1, 3, 4 built with the defaults above | No answer yet; all three are easy to change later |
| 2026-12-04 | Built: R1 (add sheet says the year, form preset to January), R2 (moved = cumulative `balance_flow` line item; worth = investments with minus without at the same quantile, an approximation as the twin gives no paired quantiles; needed amount = buffer + monthly amount, the engine rule), R6 (no extra "By Dec 2036" line, since `plain()` and the chart readout already say it; hidden when the choice doesn't move net worth), R4 sources labelled "official figures" (a fee page is not statistics), R7 offer passed as the job's known salary, compare picks one choice at a time for drivers | What the build found; R1 to R7 otherwise as written |
| 2026-12-04 | R10 built (`msc`, `epfl`) with one deviation: "Reduce my job to …%" does not send `change_workload`, because the twin applies it only to "employed" months and does nothing while studying (checked: identical result to "keep"). It sends `side_income_mode: fixed` with the share of the person's own `income_main` monthly mean instead. "Back to my current job" left out: no event brings the current job back after `none` or `fixed`. Semesters default to 4 (the twin's typical master length) because the typical duration is not in the API and the job month needs it | Found while verifying with Yara and Aline; a backend fix (change_workload and job return in student mode) would make both options clean |
| 2026-12-04 | R12 built with small deviations: "What changes" shows up to two phases (from the choice's own events: start, end of studies), each with its three biggest line-item differences (≥ CHF 20 a month, a typical month in the phase's first year, "without → with") plus a "Left over a month" row; one "in Money ›" link per phase opens the Money view at that year (not one link per amount). Study period shaded on the impact chart. "How the twin models this" folds the catalogue's `effects`, leaving out the doctoral-salary line unless the choice is a PhD | A table per phase reads faster than a sentence of amounts; a link per amount was too many targets on a phone |
| 2026-12-04 | R14 built as written. The "save then buy" state is derived on every run (`syncPlaced`: spent the month after its date unless kept as a target only, `g.skip`); a purchase dated in the last month of the horizon is not spent (it would fall on its own scoring month). The goal sheet's "what it costs" lists only goals dated on or after the purchase, plus net worth Dec 2036; the "what it takes to reach 60 %" help now also shows for purchases. Checked with Yara: house CHF 40k by 2032 95 % → 59 % with a CHF 20k car in 2028, back to 95 % with the car in 2033 | Nicola: a car goal did not lower the house goal's chance |
| 2026-12-04 | Fox scarf: five more colours in the survey's first step (blue, green, pink, yellow, purple; eight in a 4 × 2 grid) | Nicola asked for more colours; a cosmetic change outside R1–R14 |
