# Persona encoder

The component described in [`persona-encoder-plan.md`](../persona-encoder-plan.md), built
against the synthetic data in [`Data/`](../Data). It turns a person's transaction history
into profile fields for the twin, each tagged with provenance and confidence, and it
never projects money itself. Every number below comes from one run of
`run_pipeline.py` (seed 7, CPU).

**Headline.** The encoder trains and learns real structure, but on this dataset its
probe does **not** beat raw aggregate statistics, and the gap is large. The plan
anticipated that outcome and specified a fallback: the interpretable layer, which is
what the export feeds to the simulation. The cause is measured, not guessed (see
[Why the encoder loses here](#why-the-encoder-loses-here)).

## Quick start

```bash
cd persona-encoder
pip install -r requirements.txt      # numpy, pandas, scikit-learn, torch
python -m pytest tests               # 18 fast tests, no data or training needed
python run_pipeline.py               # inspect -> pretrain -> evaluate -> export, about 11 min on an M1 CPU
python run_pipeline.py export --profile P00004   # another profile, once the encoder is trained
```

Steps can run on their own (`inspect`, `pretrain`, `evaluate`, `export`). Each writes to
`outputs/`. The device defaults to CUDA if present, else CPU. Apple's MPS ran this model
about twice as slow as the M1 CPU, so `auto` skips it (force it with `--device mps`).

## How the plan was adapted to the data

`python run_pipeline.py inspect` reproduces every fact in this table
(`outputs/data_facts.json`).

| Plan | What the data shows | What was built |
|---|---|---|
| Step 1: generate 200–500 rule-based personas | The repo already has 1,200 synthetic profiles, 24 months (2025-01 to 2026-12), 552,295 transactions, ~19 events per person-month | No generator. `data.py` loads the provided ledger. |
| Amount bins `<10, 10–50, 50–200, 200–1000, 1000+` | Every salary, every bonus and nearly every rent lands in `1000+`, which hides income level | 21 log-spaced bins (about six per decade) that keep the plan's four edges |
| Time as log-scaled recency | Lump-sum events sit on fixed calendar months: bonus in December, travel in February and August, tuition in February and September | Log recency kept; a calendar-month token added |
| Probe example: "will spend in category X rise or fall", or a per-category propensity | One-off events are drawn i.i.d. at population rates. Travel variance/mean is 0.584 against 0.573 if everyone shared one rate; unexpected expenses 0.97 against 1.0; a 2025 bonus doesn't predict a 2026 one (0.58 vs 0.55). Spend is stationary: 4 of 1,200 profiles shift income by more than 30%. | Probe **income irregularity** instead: will regular income vary by more than 12% (CV) over the next 12 months? It is the plan's own named example, it is the income noise the Monte Carlo band samples, and the generator encodes it (CV 3–6% employed, 6–10% retired/student/unemployed, 15–26% self-employed). |
| Life events as signal | All 600 are `proposed_not_executed`, with no cash effect in the ledger | Not used |
| Evaluate on a held-out slice | — | Split by profile 60/20/20, stratified by employment status. The encoder sees only training profiles and only months up to 2025-12. Labels come from 2026. Alexia (P00001) is forced into test, so her fields are out-of-sample. Probes are compared at 3, 6 and 12 months of history, since short history is where a population model could plausibly help. |

## Pipeline

```
Data/synthetic-transactions.csv
        │
tokenizer.py   each event -> [category, amount bucket, log-recency bucket, calendar month]
        │
model.py       2-layer transformer, d=64, 107k parameters, no positional encoding
train.py       masked-event pretraining: hide 15% of events (amount always, category half the time)
        │
evaluate.py    mean-pooled embedding -> probe (gradient-boosted trees; logistic regression as a check)
               compared with the same probes on 47 raw aggregates (features.py), 2,000-round paired bootstrap
        │
export.py      provenance-tagged rows for the "You" tab + inputs for starter-kit/financial_twin.py
```

## Results

Full tables, with 95% bootstrap intervals for every row: [`outputs/results.md`](outputs/results.md).

**1. Pretraining: the loss fell well below population frequencies.** These are validation
profiles on fixed masks, at the best epoch (40 of 40; the loss was still falling slowly).

| | Category CE | Amount CE | Category acc. | Amount acc. |
|---|---|---|---|---|
| Population frequencies | 2.143 | 1.899 | 0.349 | 0.280 |
| Encoder | **1.345** | **1.541** | **0.499** | **0.356** |

**2. Embeddings carry persona identity but are close to one-dimensional.** Results on
241 test profiles the encoder never saw:

| Check | Embedding | Raw aggregates | Chance |
|---|---|---|---|
| 10 nearest neighbours share employment status (never shown to the encoder) | 0.495 | 0.540 | 0.375 |
| Same person found from their other half-year, top-1 | **0.133** | 0.062 | 0.004 |
| Same person found from their other half-year, top-5 | **0.382** | 0.133 | 0.021 |

Participation ratio is 1.6 of 64 dimensions, and the top component holds 79% of the
variance. Mean pooling is close to collapse.

**3. Probe: raw aggregates win clearly; the embedding adds nothing on top.** PR-AUC of the
gradient-boosted probe on 241 test profiles (21 positive; base rate 0.087):

| History | Aggregates | Embedding | Both | Embedding − aggregates (95% CI) |
|---|---|---|---|---|
| 3 months | 0.819 | 0.123 | 0.833 | −0.70 [−0.83, −0.52] |
| 6 months | 0.971 | 0.113 | 0.979 | −0.86 [−0.92, −0.74] |
| 12 months | 1.000 | 0.187 | 1.000 | −0.81 [−0.90, −0.63] |

"Both" versus aggregates shows no clear difference at any history length. At 12 months
the embedding ranks people better than the base rate (ROC-AUC 0.672, CI excluding 0.5),
but its probabilities are no better calibrated than the base rate (Brier 0.0798 against
0.0795).

**4. The fallback layer helps most at cold start.** This is the mean absolute error of
monthly variable spending against the next 12 months' actual figures, in CHF. Using the
population mean alone gives 77.1.

| History | Own mean | Interpretable layer | Share of the person's own data |
|---|---|---|---|
| 3 months | 94.5 | **67.9** | 0.32 |
| 6 months | 72.4 | **62.8** | 0.47 |
| 12 months | 59.9 | **58.3** | 0.62 |

The population prior is worth 6.5 months of a person's own data: people differ only
modestly in variable spending (14% of the variance is between people), so a short
history is mostly noise.

## Why the encoder loses here

The pipeline measures this as well (`results.md`, "Where the signal goes"):

| Input to the probe (12 months of history) | PR-AUC |
|---|---|
| Raw CHF aggregates | 1.000 |
| Salary amount *buckets*, no model at all | 0.63–0.65 |
| Encoder states averaged over salary events only | 0.39–0.58 |
| Encoder states averaged over all events (what the plan specifies) | 0.14–0.19 |

1. **Tokenization caps the signal.** The bins are 1.4–1.7× wide, so a steady salary
   (±4%) and an irregular one (±21%) mostly stay inside the same bin. Coarse magnitude
   classes are the plan's intent, but on this task they discard most of the signal
   before any model sees it.
2. **Mean pooling dilutes what's left.** Salary events are about 12 of ~230 tokens.
   Pooling over salary events alone recovers most of the bucket ceiling.
3. **The data offers the encoder nothing it is good at.** Sequence models earn their
   keep on order and regime change ("income dropped three months ago"). This ledger is
   stationary per person with i.i.d. noise, so per-category means and spreads are close
   to sufficient statistics.

Next steps if the team keeps this component: add a within-person relative-amount token
(amount ÷ the person's running median for that category), and pool per category instead
of over all events. Only expect the encoder to beat aggregates on data with real temporal
structure.

## What the twin gets

`outputs/profile_fields_P00001.json` (Alexia, as of 2025-12-31, 12 months of history):

| Row | Value | Provenance | Confidence |
|---|---|---|---|
| Regular monthly income | CHF 1,199 / month | account | 1.00 |
| Fixed monthly costs | CHF 1,350 / month | account | 1.00 |
| Variable everyday spending | CHF 620 / month | account | 0.98 |
| Month-to-month income variation | ±8% (regular) | account | 0.99 |
| Irregular income (learned) | Unlikely (0%), no held-out skill | learned-model | 0.91 |

- **Confidence** always means the probability that the displayed statement is right:
  for an amount, that the long-run value lies within ±10% of it; for a yes/no row, that
  the yes/no is correct.
- **The learned row** only gets its own probability as confidence if it beat the
  population rate on held-out profiles (paired bootstrap, Brier score). This one did
  not, so it carries the population rate's 0.91, and the row says so.
- **`personal_share`** (0.87 for Alexia) is how much of each amount comes from her own
  months rather than the population prior. It is the overview's "how much of the profile
  is the person's own data", computed rather than asserted.
- **`simulation_inputs`** maps onto `starter-kit/financial_twin.py`:
  `monthly_income_chf` 1,198.81, `monthly_expenses_chf` 1,969.51, and `income_variation`
  0.081 for the Monte Carlo band. The source of `income_variation` is chosen by rule: the
  learned estimate is used only if its probe beat raw aggregates on held-out profiles. It
  did not, so the field carries `"account"`. This is the plan's graceful fallback,
  applied automatically.
- **`one_off_events`** lists Alexia's observed rate next to the population rate. In this
  ledger, tuition and bonus eligibility are personal, while travel and unexpected
  expenses are not (see the table above). For those two, the Monte Carlo should sample
  at the population rate.

Provenance uses `account` for ledger-derived rows. That is the tag the plan says the demo
already uses; the overview calls it `transaction`. `twin-demo/index.html`, the plan's
integration target, is not in this repository, so the JSON file is the hand-off: each
row has `label`, `display`, `provenance`, `confidence`, `confidence_label`,
`last_updated`, `method` and `feeds`, ready to map onto the `renderProfile()` list.

## Against the plan's verification list (section 5)

| Criterion | Result |
|---|---|
| Trains without errors | Yes, with 18 unit tests including a one-batch overfit |
| Real loss decrease | Yes: 4.65 to 2.89, against 4.04 for population frequencies |
| Non-degenerate embeddings | Partly: identity is retrieved 32× above chance, but the spectrum is nearly one-dimensional |
| Probe beats the naive baseline | **No**, at 3, 6 and 12 months; the gap is significant at each |

On the plan's first open question, this evidence points toward demoing the interpretable
layer and presenting the encoder as a measured production direction, rather than as the
demo's feature layer.

## Limits and responsible use

- Synthetic data only. No real transaction data is read anywhere, from UBS or elsewhere.
- The test set has 241 profiles and 21 positives, so intervals are wide. They are
  reported rather than hidden.
- Two pooling variants were explored after the main result. Both are reported as
  diagnostics, not used to replace the plan's design on the strength of the test score.
- Employment status is used only to check embedding quality. It is never inferred into
  a profile field. No sensitive characteristic is inferred from transactions.
- The outputs are inputs to a simulation, not forecasts, not recommendations and not
  financial advice. The deterministic engine stays the only thing that projects money.

## Files

| Path | Role |
|---|---|
| `run_pipeline.py` | Command-line entry point for all steps |
| `persona_encoder/config.py` | Every tunable number, with its reason |
| `persona_encoder/data.py` | Ledger loading, profile split, fast per-person windows |
| `persona_encoder/tokenizer.py` | Category, amount bucket, log recency, calendar month |
| `persona_encoder/model.py` | Tiny transformer, masking, padding |
| `persona_encoder/train.py` | Masked-event pretraining and the frequency baseline |
| `persona_encoder/features.py` | Raw aggregates (baseline) and the interpretable layer |
| `persona_encoder/evaluate.py` | Probes, bootstrap, embedding checks, diagnosis, cold start, `results.md` |
| `persona_encoder/export.py` | Profile rows and simulation inputs |
| `persona_encoder/facts.py` | The dataset measurements behind each adaptation |
| `outputs/` | `data_facts.json`, `pretraining.json`, `evaluation.json`, `results.md`, `profile_fields_P00001.json`; `encoder.pt` is git-ignored and rebuilt by `pretrain` |

## Attribution

Based on the original AI Financial Twin concept, innovation framework and synthetic data
methodology conceived and developed by Stefania Stan. The challenge materials restrict
reuse, adaptation and redistribution; check what authorisation is needed before
publishing work derived from them.

The architectural idea draws on the PRAGMA paper (arXiv:2604.08649) and the open-source
[`dynamiq-ai/pragmatiq`](https://github.com/dynamiq-ai/pragmatiq) library (Apache-2.0).
None of their code or trained weights is used here. Everything is reimplemented from
scratch at hackathon scale.
