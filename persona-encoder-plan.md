# Persona Encoder — Scaled-Down PRAGMA Design

*Companion to `project-overview.md`. This document scopes one component of that
project in detail: the step that turns a person's financial history into the
"user profile" features described in project-overview.md, Section 4 (The user
profile) and Section 9 (Architecture sketch, "Profile service").*

Based on the original AI Financial Twin concept and innovation framework
conceived and developed by Stefania Stan. This document also draws on ideas
published in the PRAGMA paper (arXiv:2604.08649) and implemented in the
open-source library [`dynamiq-ai/pragmatiq`](https://github.com/dynamiq-ai/pragmatiq)
(Apache-2.0, independent and not affiliated with Revolut). Nothing here reuses
their code or trained weights — only the architectural idea, scaled down and
reimplemented from scratch for this project.

---

## 1. Why this exists

project-overview.md leaves the persona-building step underspecified: the
profile is described as something that "gets more and more personalised" as
new information arrives (transactions, documents, survey answers), but not how.
The first idea on the table was a generic autoencoder over profile features.
Evaluating it raised two problems worth fixing before building:

1. An autoencoder compresses a feature *vector*; it has no native notion of
   time, order, or recency, which is exactly the structure that matters in a
   transaction history ("spent more on rent after moving," "income dropped
   three months ago and hasn't recovered").
2. "Most relevant and impactful features" is an interpretability claim an
   autoencoder doesn't make on its own — it would need a second model bolted
   on top regardless.

Looking at PRAGMA's design made both weaknesses visible by contrast: it is
built specifically for sequences of timestamped financial events, and its
authors already pair the learned representation with a simple, legible probe
rather than asking the embedding itself to be interpretable. The design below
borrows that shape, at a scale that fits a hackathon timeline rather than a
production bank deployment.

## 2. What PRAGMA / pragmatiq actually is, in brief

`pragmatiq` implements a transformer-based encoder over a user's timestamped
key-value events (transactions, app sessions, trades, profile fields). Its
pipeline:

- **Tokenizer** — bins numeric values, encodes categorical fields, encodes
  time since each event on a log scale.
- **Model** — profile/event/history transformer encoders with time-aware
  attention, pretrained with a masked-language-model (MLM) objective: mask
  some events, predict them from the rest of the sequence.
- **Downstream** — the pretrained encoder produces an embedding per user; a
  separate, simple probe (gradient-boosted trees by default) turns that
  embedding into a prediction for a specific task (e.g. default risk).
- **Serving** — ONNX export, a Triton backend, monitoring dashboards.

For a hackathon prototype, only the first two bullets are worth reimplementing.
The serving stack is production infrastructure this project doesn't need, and
the full model was trained on Revolut's real transaction data, which the
open-source repo does not include — anyone using it starts from the same
cold-start position we're in.

## 3. The scaled-down design

The two parts of PRAGMA scale down very differently, and the design below
treats them differently on purpose.

### 3.1 The tokenizer — kept in full, cheap either way

This part doesn't need a population of users or any training at all; it's
feature engineering, and it's worth doing properly regardless of what model
sits on top of it.

- **Amount → bucket.** Log-scaled bins (e.g. `<10, 10–50, 50–200, 200–1000,
  1000+` CHF) rather than raw floats, so the model sees magnitude classes
  instead of noisy exact values.
- **Category → embedding.** A small learned (or, for the hackathon, fixed)
  lookup table per spending/income category (rent, groceries, salary,
  transfer, tuition, etc.).
- **Time → log-scaled recency.** Time since the event, log-scaled, so
  "yesterday" and "a week ago" are far apart but "a year ago" and "fourteen
  months ago" are close — the same reasoning PRAGMA uses for its TimeRoPE
  encoding, without needing rotary attention to get the benefit.

Output: each event in a person's history becomes a short fixed-length vector
`[amount_bucket, category_embedding, time_bucket]`.

### 3.2 The model — the part that must be scaled down carefully

The reason a transformer can't simply be made smaller to fit the timeline is
that self-supervised pretraining (the MLM objective) needs a *population* of
sequences to learn anything beyond noise — one person's history, however
detailed, gives the model nothing to generalise from. Shrinking the model
doesn't remove that requirement; only having more (even synthetic) users does.
So the scaled-down pipeline has a step PRAGMA's production version doesn't
need in the same way:

1. **Synthetic persona population.** Generate a few hundred fictional
   personas, each with a short synthetic transaction history (a simplified,
   rule-based version of pragmatiq's own agent-based generator: a handful of
   spending archetypes — student, young professional, parent — with
   randomised amounts and timing around each archetype's typical pattern).
   This satisfies project-overview.md Section 8's constraint directly: no real
   financial data is ever touched, only fictional profiles.
2. **Tiny transformer.** 2–4 layers, 64–128 hidden dimensions, plain PyTorch
   (no Lightning Fabric, no flash-attn, no mixed precision — none of that is
   needed at this scale). Trained with the same masked-event-prediction
   objective: hide a few events per sequence, predict them from the rest.
3. **Embedding extraction.** Once trained, run any profile — including the
   demo's single fictional persona — through the encoder to get one dense
   vector summarising their financial behaviour.
4. **Probe.** A small gradient-boosted-trees or logistic-regression model on
   top of the embedding, trained to predict something legible from the
   synthetic population (e.g. "will this archetype's spend in category X rise
   or fall next month," or a simple propensity score per category). The probe,
   not the raw embedding, is what becomes a profile field — this is what
   actually answers "most relevant and impactful features," and it's auditable
   in a way the embedding alone is not.

### 3.3 Where this plugs into what's already built

This stays an *input* to the existing pipeline, not a replacement for it:

```
Synthetic population → tokenizer → tiny transformer (MLM) → embedding
                                                                  |
                                                                  v
                                                    probe → legible features
                                                                  |
                                                                  v
            (project-overview.md profile object, Section 4) -----+
                                                                  |
                                                                  v
         twin-demo simulation engine (deterministic + Monte Carlo,
         already built — unchanged by this component)
```

Concretely, the probe's output becomes new rows in the "You" tab of
`twin-demo/index.html` (the `renderProfile()` source/confidence list), each
tagged with its own provenance (`learned-model`, alongside the existing
`survey` / `account` / `document` tags) and a confidence value — consistent
with the project's existing rule that every profile field carries provenance
and confidence metadata.

This placement matters for a reason stated explicitly in project-overview.md
Section 6: **no single life score, no black-box recommendation.** The
simulation engine — the deterministic cash-flow equations and the Monte Carlo
band — stays the only thing that produces a financial projection. The persona
encoder only ever produces *inputs* to that simulation (refined estimates of,
say, discretionary spend or income volatility); it never outputs a forecast or
a recommendation itself. That keeps the whole system auditable: every number
the user sees traces back to either their stated data or the explicit
equations in Section 5, never to an opaque model output.

## 4. Hackathon scope

**In, for this prototype:**
- A rule-based synthetic generator producing 200–500 fictional personas with
  short transaction histories.
- The tokenizer (amount bucketing, category embedding, log-time encoding).
- A tiny transformer trained with the MLM objective on that synthetic
  population.
- One downstream probe, evaluated against a naive baseline (raw aggregate
  stats) on a held-out slice of the synthetic population, with the comparison
  reported honestly (ROC-AUC / PR-AUC, or simpler, whatever the chosen task
  supports).
- Wiring one profile's probe output into the demo's existing "You" tab as a
  new provenance-tagged field.

**Out, for now:**
- Any real transaction data, from UBS or anywhere else.
- GPU training, Lightning Fabric, flash-attn, ONNX export, Triton serving,
  monitoring dashboards — none of the production infrastructure.
- Multi-task pretraining, AML/graph features, LoRA fine-tuning.
- Any claim that the embedding or probe constitutes financial advice or a
  recommendation — it strictly feeds the simulation engine's inputs.
- A fallback: if time runs out before this component works end to end, the
  profile layer degrades gracefully to the simpler interpretable feature
  approach already discussed (recency-weighted aggregates, no model), which is
  fully compatible with the same provenance/confidence schema and requires no
  training at all.

## 5. Implementation estimate

| Step | Effort |
|---|---|
| Synthetic persona/transaction generator | 0.5–1 day |
| Tokenizer | 0.5 day |
| Tiny transformer + MLM training loop | 1–2 days |
| Training runs + sanity checks (loss curve, embedding structure) | ~1 day |
| Probe + baseline comparison | 0.5–1 day |
| Integration into the demo's profile view | 0.5–1 day |
| Debugging / write-up buffer | 1 day |
| **Total, one person, focused** | **~5–8 working days** |

Code can be drafted quickly, but a version that's actually verified — trains
without errors, shows a real loss decrease, produces non-degenerate embeddings
(similar synthetic personas land near each other), and a probe that beats the
naive baseline — takes iteration, not just generation. Budget accordingly
against the challenge deadline; this is realistically a stretch component, not
a day-one deliverable.

## 6. Open questions

- Is this in scope for the challenge submission itself, or is it better
  positioned as a "production direction" paragraph in `project-overview.md`
  with the simple interpretable feature layer as what's actually demoed?
- What's the one task the probe should predict, concretely? ("Will spend in
  category X rise next month" is easy to synthesize data for; something closer
  to the app's actual goals (e.g. savings-rate stability) may be more relevant
  but harder to generate a believable synthetic signal for.
- Team size and who owns this piece, given it's a self-contained ML component
  separable from the rest of the app.
