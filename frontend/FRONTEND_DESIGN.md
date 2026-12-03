---
noteId: "98ea8ca0ef2611f1b99ca907ddfcd6d9"
tags: []

---

# Life Path — Frontend Design

**Scoping draft · 3 December 2026 · frontend of the AI Financial Twin**

This file covers what the user sees and touches. It combines our frontend ideas with the
team's `project-overview.md` and `Financial Twin — interface demo.md` (the twin, the
financial model, goals and trade-offs).
The backend and the model are described there. This file only repeats what the frontend
needs from them, in section 9.

Clickable demo: [`frontend/demo/index.html`](demo/index.html). Open it in a browser, no build step.

---

## 1. The idea in one paragraph

A line-drawn fox, **Topsy** (the UBS mascot), walks along a winding path, and the path is the user's life. The
**past is above** them, finished and locked. The **future is below**, and it can still
be changed. Life parts such as a master's, a job, a flat or investing sit along the path
as small line-art icons. Tap one and it opens like a room item in the Focus Friend app:
you see its routes, switch between them, edit the numbers behind them, and see straight
away what that does to your money and your goals. Goals come from a short survey at the
start. When two choices clash (a PhD and buying a home by 2031), the app says so plainly.
It never says which life is better.

**Tone:** calm, clear, a little playful. The interaction feels like Focus Friend; the look follows UBS's editorial line-art illustrations (section 6).

**Character: Topsy the fox.** One character for everyone, which also takes care of the
gender question. Users personalise Topsy with a scarf colour (red, blue or purple in the
demo; more accessories later). Topsy is UBS's mascot and UBS's property: check with the
challenge organisers how we may use it (look, name, in the pitch) before we draw or
present it. The demo ships a generic placeholder fox, and the real Topsy art goes in
`assets/char-fox.png`.

---

## 2. Principles (from the decision-science review, applied to the UI)

1. **Guide, but from the user's own goals.** The team wants the app to help people reach
   a decision, so a route can carry a **"Best fit for your goals"** tag. It's computed
   only from what the user told us: the route that reaches the most of their goals on
   time, then leaves the most money by the horizon. The rule is printed under the
   routes, and changing a goal or an assumption can change the pick. Still no single
   "life score" and no advice: this is the line the team overview draws, and the
   tag is our compromise with it (to confirm with the team).
2. **Equal vividness.** Every route of an aspect gets the same art size, same colours,
   same animation. Only the *selected* state is marked, and it's marked the same way
   for every route.
3. **More saving isn't automatically better.** Wording such as "costs you 11 months on
   the home goal" rather than "worse".
4. **Every number shows what it assumed.** Each route card has an "Assumptions" section
   with editable values.
5. **The past is the past.** Once time passes an event, it locks. You can read it but
   not edit it.
6. **Conditional, not a forecast.** The disclaimer line sits on the Money screen and in
   the route editor.

---

## 3. Screens

### 3.1 Onboarding survey (first run)

Three short steps, one question group per screen, big buttons.

| Step | Asks | Feeds |
| --- | --- | --- |
| You | name, scarf colour for Topsy, age, city | profile identity, sprite |
| Now | studying or working, monthly income, rent, savings | opening financial state |
| Goals | pick from a list, then set amount and year for each; mark one as most important | goals with target, date, weight |

Goal list for the demo: emergency fund, buy a home, travel year, pay off a loan,
retire early (just a label, no model yet).

The survey later grows with documents and account data ("the twin that sharpens").
That shows on the **Twin** tab as a "how well the twin knows you" percentage.

### 3.2 Life path (home)

- A vertical, scrollable map. Each year is a band; the year and the character's age
  are written in the left margin.
- The **path** is a thick, winding dirt road. Behind the character it's solid and
  slightly darker (walked); ahead of them it's lighter and dashed at the edges.
- The **character** stands on today, with a soft idle bob. A dotted line marks "today".
  The view opens scrolled to the character.
- **Aspects** hang off the path at the year they start, alternating left and right,
  with a short connector. Each shows its icon, its name and the selected route.
  - Past aspect: full colour, small lock icon, read-only.
  - Future aspect: full colour, tappable.
  - Undecided aspect: icon drawn with a dashed outline ("Career: not decided").
  - Aspect with a goal conflict: small red "!" badge on the icon.
- **Goal flags** sit on the path at their target year (a little flag with the
  goal name). Green if reached on the current path, red if not.
- A **"+" sign** at the end of the path (and a floating "+" button) adds an aspect.
- Top bar: name, age, liquid savings today.
- **Ghost paths:** at every decision that's still open, each route you *didn't* pick
  branches off the main trail as a faded, dashed side trail. It ends in a ghost marker
  with the route's icon, its name, and one dot per goal (green if that route reaches
  the goal on time, red if not). Tapping a ghost opens the editor with that route
  previewed. Choosing it swaps it onto the main trail, and the old route becomes a ghost.
  Past decisions lose their ghosts (the past is locked).
- Bottom tab bar: **Path**, **Money**, **Bills**, **Twin**.

### 3.3 Aspect editor (the Focus Friend moment)

A bottom sheet that slides up over the path when an aspect is tapped.

- Header: big icon, aspect name, start year.
- **Routes:** one card per route, all the same size. Tapping a card *previews* it: the
  mini chart shows current path vs this route, plus the per-goal readings. "Choose
  this route" commits it, and the path and icons update.
- **Assumptions:** the numbers behind the previewed route (salary, tuition, rent,
  duration). Each is editable, and editing re-runs the preview.
- **Add a route:** name it and set its rough cash-flow effects.
- **Conflicts:** if the previewed route makes a goal unreachable, a plain sentence:
  "Buy a home by 2031: not reached on this route (CHF 38,400 of 60,000)."
- Past aspects open the same sheet read-only, with "This already happened".

### 3.4 Add an aspect

A grid of icons: Study, Job, Housing, Move abroad, Invest, Family, Car, Gap year,
Business. Pick one, pick a start year, then it appears on the path with its default
routes and the editor opens.

### 3.5 Money

- Liquid savings chart, current path, with goal markers. When previewing a route,
  the route's line shows dashed against it.
- Key figures: savings at horizon, **lowest month**, months below the floor,
  break-even month (when comparing).
- Per-goal readings with plain consequence sentences.
- The "conditional outcomes, not a forecast" line.

### 3.6 Bills (subscription and bill check)

The twin reads the user's UBS transactions, finds payments that repeat every month,
and suggests where to save.

- Header: how many recurring payments it found and their monthly total.
- One card per payment: name, amount, source (ACCOUNT = from transactions, MOCK = demo
  stand-in). Where there's a better option, a suggestion with the saving per month,
  a one-line reason from the data, and **Apply**.
- **Apply** puts the saving on the path: every comparison re-runs, and the screen says
  what it did to each goal ("Home deposit reached 7 months earlier").
- Suggestions only. Nothing is cancelled or switched for the user.

Demo data: the synthetic transactions only contain fixed bills (rent 900, health
insurance 250, utilities 85, transport 65, telecom 45 a month for Alexia), so
those come from the data. Gym, streaming, music and cloud subscriptions are mock rows,
because the dataset has no subscription category. Suggestions in the demo: higher
health-insurance deductible, youth mobile plan, pause an unused gym, drop a second
streaming service, student music price, yearly cloud billing (CHF 183/month in total).

Backend need: a `recurring` list of `{ merchant, category, amount, cadence, lastUsed?,
suggestion?: { text, savePerMonth, reason } }`. Detecting recurring payments and
"unused" signals is backend work. The frontend only shows them and applies the saving.

### 3.7 Twin

- "How well the twin knows you" percentage and its sources: survey, documents (mock),
  account activity (mock).
- The key profile fields, editable. Any change re-runs everything.
- A note that the prototype uses fictional data only.

### 3.8 Time passing

In the product, time passes for real. In the demo, a small "next 6 months" button
moves the character forward. Any aspect whose start date is now behind the character
locks with its selected route. This shows the "you can't change it after the fact" rule.

---

## 4. Branching: ghost paths on the trail (decided)

The forks live in the trail, not in the charts (see 3.2, ghost paths). Earlier
options we sketched, kept for reference: a route list only in the editor, and a
horizontal swipe between columns at each fork.

Still open:

- **Uncertain outcomes inside one route.** For example, a cheap 2-month sublet that may
  lead to a cheap long-term flat (55%), a mid-price one (30%), or temporary housing
  (15%), against an expensive open-ended lease you can only leave with 3 months' notice.
  These would show as smaller ghost trails splitting off a route, with the likelihood on
  each, and the editor would show the expected and the worst case. Needs the backend to
  return outcome branches with probabilities.
- **Scenario focus for the pitch:** apprenticeship vs Gymnasium, and sublet vs open
  lease, are candidates next to Alexia's master's decision.
- A fork inside a fork beyond that: not for the demo.

---

## 5. Aspects and routes in the demo

Fictional profile: **Alexia**, 21 in 2026, final bachelor's year at EPFL, Lausanne,
CHF 8,000 saved. (Name and Topsy's scarf change in onboarding.)

| Aspect | Starts | Routes | Default |
| --- | --- | --- | --- |
| Bachelor at EPFL | 2023 | (past, locked) | done |
| Summer internship | 2025 | (past, locked) | done |
| Study after bachelor | Sep 2027 | Start working · MSc at ETH Zurich · MSc abroad · MSc then PhD at ETH | MSc at ETH |
| Career | after studies | Not decided (industry average) · Bank trainee programme · Start a business | Not decided |
| Investing | 2028 | Keep it in savings · ETF plan CHF 300/month · Pillar 3a | Keep it in savings |
| Housing | 2031 | Keep renting · Buy a flat · Shared flat | Keep renting |

Goals from the survey: **Emergency fund** CHF 12,800 by 2029 · **Home deposit**
CHF 60,000 by 2031.

The PhD route vs the home goal is the built-in conflict for the pitch.

---

## 6. Art direction

**UBS editorial line-art style** (reference images in the team's `UBS/images` folder).

- **Line:** thin, even black outlines (about 1.5 px at display size), round ends, no
  shading, no gradients. Slightly loose, hand-drawn feel is fine.
- **Fill:** mostly white. Flat light greys for surfaces (a table top, a jacket, the
  walked part of the path).
- **Accent:** one bright red, used sparingly, about one red thing per scene: the fox,
  a door, a flag, a scarf. Red also marks what needs attention (today, a goal missed,
  the main button).
- **People:** faceless figures, as in the references. Topsy keeps eyes and a nose so
  the character stays friendly.
- **Scenery:** mountains with a grey face, clouds as single outlines, birds as small
  "v" strokes, potted plants, little houses. Swiss landscape, lots of white space.
- **Type:** UBS uses Frutiger, which isn't free. The demo uses **Source Sans 3** (light
  for big headings, semibold for labels).
- **UI:** white surfaces, 1 px light grey dividers, square-ish corners (2 px), black
  outline buttons, red primary button, no shadows.

| Use | Hex |
| --- | --- |
| Ink (lines, text) | `#111111` |
| Paper | `#ffffff` |
| Light grey (fills, walked path) | `#e6e6e6` |
| Panel grey | `#f4f4f4` |
| Mid grey (ghost paths, secondary text) | `#9b9b9b` / `#6b6b6b` |
| Divider | `#e0e0e0` |
| Red accent | `#E60000` |

### 6.1 Drawing icons in Procreate (step by step)

1. **New canvas:** **512 × 512 px** per icon (1024 × 1024 for Topsy), RGB.
2. **Brush:** Inking → **Studio Pen** or Calligraphy → **Monoline**, black, size so the
   line is about **12–14 px thick** on the 512 canvas (the app shrinks it to roughly
   1.5 px). Use the same brush and size for every icon so the lines match.
   StreamLine around 30–50% gives smooth, even lines.
3. **Layers:** line art on top. Fills (white, `#e6e6e6`, red `#E60000`) on a layer
   *underneath*, with ColorDrop or Reference + fill. Keep the background layer
   **hidden** so the export is transparent.
4. **Composition:** keep about 10% empty margin on every side; the icon must still
   read at 32 px, so draw one object, not a scene.
5. **Palette:** add the hex values above as a palette (Colours → Palettes → + → tap a
   swatch → enter the hex) so the red matches exactly.
6. **Export:** Actions → Share → **PNG** (transparent). No need to resize; the app
   scales it down.
7. **Name the file** exactly as in the list below and AirDrop it to the laptop into
   `frontend/demo/assets/`.

### 6.2 Sprite list (file names)

Drop PNGs into `frontend/demo/assets/`. The demo loads `assets/<name>.png` if it exists
and falls back to its built-in placeholder sprite if it doesn't, so art can arrive one
file at a time.

| File | What | Priority |
| --- | --- | --- |
| `char-fox.png` | Topsy standing, facing forward. (The scarf colour picker only recolours the placeholder for now.) | 1 |
| `char-fox-walk.png` | optional 2nd frame for the walk bob | 3 |
| `icon-study.png` | graduation cap | 1 |
| `icon-job.png` | briefcase | 1 |
| `icon-home.png` | little house | 1 |
| `icon-invest.png` | sprouting coin / plant in a pot | 1 |
| `icon-abroad.png` | plane or suitcase | 2 |
| `icon-phd.png` | stack of books / scroll | 2 |
| `icon-business.png` | shop awning | 2 |
| `icon-intern.png` | ID badge | 2 |
| `icon-family.png`, `icon-car.png`, `icon-gap.png` | for "add an aspect" | 3 |
| `flag-goal.png` | small flag on a pole | 2 |
| `deco-*.png` | scenery: mountain, tree, cloud, plant (the demo draws these in code for now) | 3 |
| `lock.png` | tiny padlock | 3 |

Priority 1 is what the pitch needs; the placeholders cover everything else.

---

## 7. Tech stack

- **Demo (now):** one self-contained `index.html` (HTML, CSS, vanilla JS, inline SVG).
  It includes a small monthly cash-flow engine so it runs on its own.
- **Real build (if time):** Vite + React + TypeScript in `frontend/`, the same screens as
  components: `LifePath`, `Character`, `AspectNode`, `AspectSheet`, `RouteCard`,
  `AssumptionField`, `MoneyChart`, `GoalReading`, `AddAspectGrid`, `Survey`.
- Fonts: **Source Sans 3** (Google Fonts) as a free stand-in for UBS's Frutiger.
- Phone-first: designed at 390 × 844, centred in a phone frame on a laptop.

---

## 8. Interaction details

- **Tap aspect** → sheet slides up (250 ms ease-out). The path dims behind it.
- **Tap route** → preview, chart animates. **Choose this route** → the sheet closes,
  the aspect icon does a small hop and the goal flags recolour.
- **Edit an assumption** → re-run on input (debounced about 150 ms).
- **Scroll** → the character stays where today is; it doesn't follow the scroll.
- **Reduced motion** → no bob, no hop, no slide (instant).

---

## 9. What the frontend needs from the backend (contract draft)

The demo has its own simple engine; these are the shapes we'll swap it for. Names are
suggestions, so change them in your MD and we'll match.

```ts
type Profile = {
  name: string; scarf: number; birthYear: number; city: string;
  today: string;                          // "2026-12"
  savings: number; monthlyIncome: number; monthlyCosts: number;
  fields: { key: string; value: number | string; source: "survey" | "document" | "account" | "default";
            confidence: number; updated: string }[];
  ownDataShare: number;                   // 0.62 → "62% is your own data"
};

type Goal = { id: string; name: string; target: number; date: string; weight: number };

type Aspect = {
  id: string; kind: "study" | "job" | "housing" | "invest" | "abroad" | "business" | string;
  name: string; start: string;            // "2027-09"
  routes: Route[]; selectedRouteId: string | null;  // null = not decided
  locked: boolean;                        // true once start < today
};

type Route = {
  id: string; name: string; blurb: string;
  assumptions: { key: string; label: string; value: number; unit: "CHF/mo" | "CHF" | "months" | "%" }[];
  events: Event[];                        // as in the project overview, section 5
};

type SimulateRequest  = { profile: Profile; goals: Goal[]; aspects: Aspect[]; preview?: { aspectId: string; routeId: string } };
type SimulateResponse = {
  months: string[]; savings: number[]; band?: { p10: number[]; p90: number[] };
  previewSavings?: number[];
  metrics: { atHorizon: number; lowest: number; lowestMonth: string; monthsBelowFloor: number; breakEven?: string };
  goals: { id: string; reached: boolean; reachedOn?: string; shortfall?: number; deltaMonths?: number; sentence: string }[];
  conflicts: { aspectId: string; routeId: string; goalId: string; sentence: string }[];
};
```

The explanation layer (LLM) may fill `sentence` fields. It explains; it doesn't compute or
recommend.

---

## 10. Open questions

- [ ] Uncertain outcomes as ghost trails, and which scenarios the pitch uses (section 4).
- [ ] "Best fit for your goals" tag vs the team overview's "never recommend" (section 2).
- [ ] Bank-app framing (top bar shows a bank name?) or standalone app?
- [ ] Does time pass in real time only, or keep the demo "next 6 months" button in the pitch?
- [ ] How many aspects before the path gets crowded? (Ten would need zooming or grouping by life stage.)
- [ ] Who draws which sprites, and by when? Priority 1 list needed by the morning of 4 Dec.
- [ ] Does the backend return the 10–90 band, or do we skip it in the UI?

---

## Attribution

Based on the original AI Financial Twin concept and innovation framework by Stefania Stan.
