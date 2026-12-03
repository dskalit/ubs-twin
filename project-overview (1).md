# AI Financial Twin — Project Overview

**Scoping draft · 3 December 2026**

An interactive life-path canvas inside a banking app. A person opens it and sees one
straight line: their life as it currently runs. They add aspects of life to either
side of that line — university, housing, career, a move abroad — and tapping one
slides the view into a branching panel where each strategy for that aspect can be
switched on and off. Every switch recomputes the financial trajectory of the years
ahead and shows how the choice sits against the goals the person has stated.

The point is not to predict one future. It is to make several futures explorable,
side by side, with the assumptions visible and editable.

---

## 1. Context

This builds on the AI Financial Twin challenge framing: represent a financial state,
change something meaningful, recompute the consequences, compare alternatives, explain
the assumptions and trade-offs. The challenge supplies a fictional starting profile —
Alexia, 20, a student in Lausanne with CHF 8,000 saved, weighing work against a
master's against moving abroad — and asks for a prototype that demonstrates a
clearly defined financial state, at least one meaningful what-if intervention, a
baseline-versus-alternative comparison grounded in calculations, and transparent
assumptions.

Two things distinguish this concept from a scenario calculator:

1. **The canvas.** Life decisions are not a dropdown. Laying them out as a spine with
   branches makes the structure of a life visible — which decisions are independent,
   which gate others, which cluster in the same two years.
2. **The twin that sharpens.** The profile starts from a survey, deepens with uploaded
   documents, and in the product vision keeps deepening from account activity. Each
   new fact narrows the assumptions the model has to guess at.

A separate decision-science review for this project covers the relevant literature on
delay discounting, episodic future thinking, simulated experience and the steering risk
of vivid future-self interfaces. Section 6 below carries its design consequences.

---

## 2. Core concept: the life-path canvas

**The spine.** A vertical timeline from today to a horizon the person sets (default ten
years), marked in years and ages.

**Aspects.** Nodes attached to the spine at the point in time they start, alternating
left and right. Each has an icon, a name and a current state. Examples: University,
Housing, Career, Family, Relocation, Debt.

**Branches.** Tapping an aspect slides it into focus and fans out its strategies — for
University: start working now, MSc in Zurich, MSc abroad. Each is selectable. Selecting
one makes it part of the active path; the spine redraws with that branch folded in.

**Impact.** Any selection triggers a recompute. The person sees the new savings
trajectory against the baseline, the months where money gets tight, and a per-goal
reading of what the choice helps and what it costs.

**Strategies are user-extensible.** "Add a strategy" lets someone describe an option the
app did not think of, name its cashflow consequences, and compare it like any other.

---

## 3. User journey

1. **Enrol.** Open the twin from the bank app. The account provides the opening financial
   state — balances, regular income, recurring outflows.
2. **Survey.** Personal situation, household, plans already in motion, and goals with
   dates and weights.
3. **Documents (optional).** Tuition schedules, a tenancy agreement, a pension
   statement, an employment contract. Each extracted field replaces a model guess.
4. **Canvas.** The spine appears with whatever is already known placed on it.
5. **Explore.** Add aspects, open branches, select and deselect, read the impact.
6. **Return.** The profile keeps sharpening. Earlier comparisons get recomputed on
   better assumptions, and the app says which numbers moved and why.

---

## 4. The user profile

The profile is a typed object, and every field carries three things beyond its value:
its **provenance** (survey, document, transaction, model default), its **confidence**,
and its **last updated** date. The person can inspect and correct any of it.

| Group | Examples | Typical source |
| --- | --- | --- |
| Identity and household | age, location, dependants, residence status | survey |
| Income | net monthly pay, pay frequency, variable components | account, contract |
| Outflows | rent, insurance, transport, discretionary spend | account |
| Balance sheet | liquid savings, pension, investments, loans, loan rates | account, statements |
| Commitments | tuition, notice periods, lease end dates | documents |
| Goals | target amount, target date, weight | survey |
| Preferences | horizon, tolerance for a thin month, willingness to borrow | survey, elicitation |

**Progressive personalisation.** Every field starts as a population default and is
replaced as evidence arrives. The interface shows how much of the profile is the
person's own data rather than a default, because a twin built mostly on defaults is
not personal and should not pretend to be.

**A caution.** Inferring preferences from behaviour is less reliable than it looks:
behavioural measures of discounting and self-regulation retest at roughly half the
reliability of plain survey questions. Ask people what they want rather than deducing
it from their spending, and treat any inferred preference as a weak prior the person
can overwrite.

---

## 5. The financial model

A deterministic monthly cash-flow core, wrapped in a sampler for uncertainty. No
language model anywhere in the arithmetic.

### State

For each month *t* from 0 to the horizon *T*:

- `S_t` — liquid savings
- `A_t` — illiquid assets (pension, investments)
- `L_t` — liabilities
- flows: net income `y_t`, living costs `c_t`, debt service `d_t`, one-offs `k_t`

### Transitions

```
S_{t+1} = S_t · (1 + r_S/12) + y_t − c_t − d_t + k_t
A_{t+1} = A_t · (1 + r_A/12) + a_t
L_{t+1} = L_t · (1 + i_L/12) − p_t
```

where `a_t` is asset contribution, `p_t` principal repayment, `r_S` the savings rate,
`r_A` the asset return and `i_L` the borrowing rate.

### Life events as modifiers

A branch is a set of events. Each event is a window plus a set of modifiers on the flows:

```
event = {
  start, end,
  income:   { factor, delta },
  costs:    { factor, delta },
  oneoff:   { month, amount },
  assets:   { delta, contribution },
  debt:     { delta, rate, term }
}
```

An MSc in Zurich, for Alexia, is roughly: income × 0.25 for 24 months (part-time work),
costs + CHF 400/month (living away), one-off tuition each semester, then income × 1.35
from month 25 onward. Every one of those numbers is an assumption the person can see
and change.

### Baseline and alternative

The baseline is the empty event set — the current path carried forward. Any selection
produces an alternative. Both run over identical months and identical background
assumptions, so the difference between them is attributable to the choice alone.

### Comparison metrics

- savings at horizon
- **lowest month** — the minimum of `S_t`, the number that tells you whether a plan
  is survivable rather than merely profitable
- months with `S_t` below a user-set floor
- break-even month, where the alternative overtakes the baseline
- time to each goal

### Uncertainty

Sample the parameters that genuinely are not known — job-search duration, starting
salary, rent growth, one income shock — from stated distributions. Run a few hundred
trajectories and show the median with a 10–90 band, plus the probability of falling
below the floor. The distributions are declared and editable; this is conditional
exploration, not forecasting.

---

## 6. Goals and trade-offs

Each goal is a target, a date and a weight. For a given path, each goal gets an
attainment reading and a plain-language consequence: *"Reaches CHF 20,000 by 2030 —
eleven months later than the baseline."*

Three rules that follow from the decision-science review:

- **No single life score.** Per-goal readings only. A weighted total would rank lives
  on one number and hide exactly the trade-off the person opened the app to see.
- **More saving is not automatically better.** Spending on a degree or a move can be
  the better decision. The app compares; it does not reward patience.
- **Equal vividness for every branch.** Vivid future-self interfaces measurably move
  choices — in one recent experiment, showing two future-self avatars shifted a third
  of participants' stated decisions. Any animation, colour or narrative detail given
  to one branch must be given to all of them, and presentation effects should be tested
  rather than assumed absent.

---

## 7. Prototype scope

**In**

- One fictional profile (Alexia), fully specified
- Three or four aspects with two to three branches each
- The deterministic engine plus the trajectory sampler
- Baseline-versus-alternative comparison with the metrics above
- An assumptions panel, every value editable, every number traceable
- Per-goal readings
- Mobile web interface with the slide-to-branch interaction
- A short written account of the model, its units and its limits

**Out, for now**

- Live bank integration and real transaction data
- Document OCR and field extraction (mock the output instead)
- Preference estimation from behaviour
- A real tax and pension engine — use a flat declared rate and say so
- Accounts, persistence, multi-user
- Any recommendation of one path over another

---

## 8. Data and responsible modelling

The challenge brief is explicit: use synthetic or appropriately licensed public data,
and do not upload real, confidential or identifiable personal financial records. The
prototype therefore runs entirely on fictional profiles. The account-integration and
document-upload features are described as product vision and demonstrated with
synthetic stand-ins.

If this ever reads real account data, the requirements are consent per data category,
minimisation, a profile the person can inspect and correct, and no silent inference of
sensitive characteristics from transactions. Worth stating in the write-up even though
the prototype does not go there.

The app presents conditional outcomes, never guaranteed forecasts, and never
personalised financial advice. Every screen that shows money shows what it assumed.

---

## 9. Architecture sketch

```
Mobile web client  ──  life-path canvas, branch panels, impact views
        │
Profile service    ──  typed profile, per-field provenance + confidence
        │
Simulation engine  ──  pure functions: cash-flow core + Monte Carlo wrapper
        │
Goal evaluator     ──  per-goal attainment and consequence strings
        │
Explanation layer  ──  LLM narrates deltas and assumptions in words
```

The explanation layer explains; it does not compute and does not recommend. Keeping the
arithmetic in auditable code is what lets every number be traced to an assumption.

---

## 10. Open questions

- [ ] Is this a challenge submission, a course project or thesis work? It decides how
      much of section 7 is realistic.
- [ ] Team size and time available.
- [ ] Is the bank-app framing fixed, or is a standalone app acceptable?
- [ ] Currency and jurisdiction: CHF with Swiss tax and pension rules, or a declared
      flat rate for the prototype?
- [ ] Does the app ever recommend, or strictly compare? This shapes the whole interface.
- [ ] Which aspects make the demo? University, housing and career cover the student
      case; a relocation branch shows off the model's reach.
- [ ] Is anyone evaluating the interface with users, or is the prototype the deliverable?

---

## Attribution

Based on the original AI Financial Twin concept and innovation framework conceived and
developed by Stefania Stan. The challenge materials restrict reuse, adaptation and
redistribution — check what authorisation is needed before publishing or presenting
work derived from them.
