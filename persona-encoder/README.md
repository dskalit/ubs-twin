# Persona encoder

The component described in [`persona-encoder-plan.md`](../persona-encoder-plan.md), built
against the synthetic data in [`Data/`](../Data). It turns a person's transaction history
into profile fields for the twin, each tagged with provenance and confidence, and it
never projects money itself. Every number below comes from `run_pipeline.py` (seed 7, CPU).

**Headline.** The encoder trains and learns real structure, but its probe does **not**
beat raw aggregate statistics on this dataset. The cause was traced in two steps:

1. **The plan's amount bins hid the signal.** Fixing that by adding a relative-amount
   token (v2, below) raised the embedding's PR-AUC at 12 months from 0.19 to 0.55 and
   gave the learned field real held-out skill for the first time.
2. **Averaging over every event still dilutes it.** Pooling over salary events alone
   ties the aggregates.

Training on 2.2× more people, our 719 plus 846 generated with pragmatiq, did **not** help
our users (see "Training on more people" below). Data quantity is not the bottleneck;
pooling is.

Following the plan's fallback, the export feeds the simulation from the interpretable
layer until the learned estimate wins on held-out profiles. It applies that rule
automatically.

## Quick start

```bash
cd persona-encoder
pip install -r requirements.txt      # numpy, pandas, scikit-learn, torch
python -m pytest tests               # 21 fast tests, no data or training needed
python run_pipeline.py               # inspect -> pretrain -> evaluate -> export, about 11 min on an M1 CPU
python run_pipeline.py export --profile P00004   # another profile, once the encoder is trained
python run_pipeline.py --data combined   # starter kit + pragmatiq, about 31 min; build ../unified-data first
```

Steps can run on their own (`inspect`, `pretrain`, `evaluate`, `export`, and `compare`
with `--data combined`). Each writes to `outputs/`, or `outputs/combined/` for the combined
run. The device defaults to CUDA if present, else CPU. Apple's MPS ran this model
about twice as slow as the M1 CPU, so `auto` skips it (force it with `--device mps`). To
reproduce the plan-literal tokenizer (v1), set `relative_amount = False` in
`ModelConfig` (`persona_encoder/config.py`).

## How the plan was adapted to the data

`python run_pipeline.py inspect` reproduces every fact in this table
(`outputs/data_facts.json`).

| Plan | What the data shows | What was built |
|---|---|---|
| Step 1: generate 200–500 rule-based personas | The repo already has 1,200 synthetic profiles, 24 months (2025-01 to 2026-12), 552,295 transactions, ~19 events per person-month | No generator. `data.py` loads the provided ledger. |
| Amount bins `<10, 10–50, 50–200, 200–1000, 1000+` | Every salary, every bonus and nearly every rent lands in `1000+`, which hides income level | 21 log-spaced bins (about six per decade) that keep the plan's four edges |
| Amount as a magnitude class only | Bins 1.4–1.7× wide cannot show a salary moving ±4% versus ±21%: with no model at all, salary bins reach PR-AUC 0.63 at 12 months, against 1.00 for raw CHF | **v2:** a fifth token, the amount ÷ the median of its category in the same window, in 9 classes from below −30% to above +30%. The model also has to predict it for hidden events. |
| Time as log-scaled recency | Lump-sum events sit on fixed calendar months: bonus in December, travel in February and August, tuition in February and September | Log recency kept; a calendar-month token added |
| Probe example: "will spend in category X rise or fall", or a per-category propensity | One-off events are drawn i.i.d. at population rates. Travel variance/mean is 0.584 against 0.573 if everyone shared one rate; unexpected expenses 0.97 against 1.0; a 2025 bonus doesn't predict a 2026 one (0.58 vs 0.55). Spend is stationary: 4 of 1,200 profiles shift income by more than 30%. | Probe **income irregularity** instead: will regular income vary by more than 12% (CV) over the next 12 months? It is the plan's own named example, it is the income noise the Monte Carlo band samples, and the generator encodes it (CV 3–6% employed, 6–10% retired/student/unemployed, 15–26% self-employed). |
| Life events as signal | All 600 are `proposed_not_executed`, with no cash effect in the ledger | Not used |
| Evaluate on a held-out slice | — | Split by profile 60/20/20, stratified by employment status. The encoder sees only training profiles and only months up to 2025-12. Labels come from 2026. Alexia (P00001) is forced into test, so her fields are out-of-sample. Probes are compared at 3, 6 and 12 months of history. |

## Pipeline

```
Data/synthetic-transactions.csv
        │
tokenizer.py   each event -> [category, amount bucket, log-recency bucket, calendar month, relative amount]
        │
model.py       2-layer transformer, d=64, 108k parameters, no positional encoding
train.py       masked-event pretraining: hide 15% of events (amount and relative amount always,
               category half the time) and predict them
        │
evaluate.py    mean-pooled embedding -> probe (gradient-boosted trees; logistic regression as a check)
               compared with the same probes on 47 raw aggregates (features.py), 2,000-round paired bootstrap
        │
export.py      provenance-tagged rows for the "You" tab + inputs for starter-kit/financial_twin.py
```

## Results

Full tables, with 95% bootstrap intervals for every row: [`outputs/results.md`](outputs/results.md).
The plan-literal run (v1) is kept in [`outputs/v1_plan_tokenizer/`](outputs/v1_plan_tokenizer/).

**1. Pretraining: the loss falls below population frequencies on every field.** These
are validation profiles on fixed masks, at the best epoch (40 of 40; the loss was still
falling slowly).

| | Category CE | Amount CE | Relative CE | Category acc. | Amount acc. | Relative acc. |
|---|---|---|---|---|---|---|
| Population frequencies | 2.143 | 1.899 | 1.946 | 0.349 | 0.280 | 0.252 |
| Encoder (v2) | **1.347** | **1.551** | **1.899** | **0.501** | **0.362** | **0.285** |

The relative-amount gain is small by nature: the deviation of one hidden payment is
random. What the model can learn is how widely a person's payments spread, which is
exactly what the probe needs.

**2. Probe: irregular income over the next 12 months.** PR-AUC on 241 test profiles
(21 positive; base rate 0.087). Gradient-boosted probe; logistic regression in brackets.

| History | Raw aggregates | Embedding, v1 (plan bins) | Embedding, v2 (+ relative token) | Both (v2) |
|---|---|---|---|---|
| 3 months | 0.819 (0.864) | 0.123 (0.175) | 0.109 (0.228) | 0.788 |
| 6 months | 0.971 (0.961) | 0.113 (0.205) | 0.153 (0.422) | 0.980 |
| 12 months | 1.000 (1.000) | 0.187 (0.144) | **0.554 (0.659)** | 1.000 |

- **Against aggregates:** the embedding is still clearly lower at every history length.
  At 12 months the difference is −0.45 [−0.66, −0.24]. Adding the embedding to the
  aggregates ("Both") adds nothing: there is no clear difference at 6 and 12 months, and
  at 3 months it is slightly worse (−0.031 [−0.070, −0.005]), because its extra
  dimensions are mostly noise to the probe.
- **Against the base rate:** at 12 months, the v2 embedding beats it on calibration
  (Brier 0.0620 against 0.0795, paired interval below zero), which v1 never did. With 3
  or 6 months of history, it does not.

**3. Where the signal goes.** PR-AUC of the probe fed with different inputs; the best of
the two probe types is shown.

| Input to the probe | 3 months | 12 months |
|---|---|---|
| Raw CHF aggregates | 0.864 | 1.000 |
| Salary magnitude buckets, no model | 0.342 | 0.647 |
| Salary relative-amount tokens, no model | 0.817 | **1.000** |
| v2 encoder states over salary events only | **0.855** | **1.000** |
| v2 encoder states over all events (what the plan specifies) | 0.228 | 0.659 |

The relative token removed the tokenization loss. The encoder's states carry the signal
as well as the aggregates do once they are pooled over salary events. The remaining gap
comes entirely from averaging over all ~230 events of a year, of which about 12 are
salary payments.

**4. Embedding checks: a trade-off between v1 and v2.** Results on 241 test profiles the
encoder never saw:

| Check | v1 | v2 | Raw aggregates | Chance |
|---|---|---|---|---|
| 10 nearest neighbours share employment status (never shown to the encoder) | 0.495 | 0.460 | 0.540 | 0.375 |
| Same person found from their other half-year, top-1 | 0.133 | 0.033 | 0.062 | 0.004 |
| Same person found from their other half-year, top-5 | 0.382 | 0.137 | 0.133 | 0.021 |
| Effective dimensions (participation ratio, of 64) | 1.6 | 2.9 | — | — |

v2 spends capacity on how amounts vary and loses some ability to tell individual people
apart. Both versions remain low-dimensional.

**5. The fallback layer helps most at cold start.** This is the mean absolute error of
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

## Training on more people: starter kit + pragmatiq

`python run_pipeline.py --data combined` trains the same v2 encoder on 1,565 people instead
of 719:
- Our training people.
- 846 people from pragmatiq's generator, converted to our format in
  [`../unified-data`](../unified-data/README.md).

Our people keep exactly their v2 split, so both encoders are scored on the same 241 test
people. They also get the same validation masks and the same probes. Re-scoring v2 on
those masks reproduces its recorded losses exactly. Differences are paired bootstrap
intervals. Full tables are in `outputs/combined/comparison_with_starter_only.md`.

**It did not help our users.**

| Same 241 starter-kit test people | Starter kit only (v2) | + pragmatiq | Paired difference |
|---|---|---|---|
| Probe PR-AUC, 12 months, mean pooling, gbt | 0.554 | 0.334 | −0.219 [−0.488, +0.082] |
| Probe PR-AUC, 12 months, mean pooling, logreg | 0.659 | 0.559 | −0.100 [−0.318, +0.117] |
| Probe PR-AUC, 3 months, salary pooling, logreg | 0.855 | 0.847 | −0.008 [−0.100, +0.072] |
| Masked-event category CE (lower is better) | **1.347** | 1.494 | |
| Masked-event amount CE | 1.551 | **1.536** | |
| Masked-event relative-amount CE | 1.899 | **1.855** | |
| Same person found from the other half-year, top-1 (chance 0.004) | 0.033 | 0.058 | |
| Participation ratio (of 64 dimensions) | 2.9 | 4.4 | |

- **Probe:** none of the 12 probe differences (3 histories × 2 poolings × 2 probes) is clear
  in either direction, and 11 of 12 point estimates are lower.
- **Alexia's learned row loses its held-out skill.** Against the population rate, its Brier
  interval now includes zero. So the combined export shows "Unlikely (3%), no held-out skill"
  at the population rate's 0.91, as the gate intends. `outputs/encoder.pt` (v2) stays the
  encoder the twin uses.
- **Better:** predicting amounts and relative amounts, telling people apart (14 people
  instead of 8 found from the other half-year), and using more dimensions.
- **Worse:** predicting categories on our data. pragmatiq's mix (about 30 events a month,
  mostly card payments in retail, transport and leisure) shifts what the model expects.

**Why.**
1. The diagnosis had already shown that the irregular-income signal survives tokenizing and
   encoding: salary-only pooling ties the aggregates with 719 people. What loses it is the
   mean over every event, and more people do not change that.
2. pragmatiq's irregular income is mostly missed-payment shocks rather than steady variation.
   On its own 283 test people (33% positive), every method is weak: aggregates reach PR-AUC
   0.45–0.61. The embedding ties them at 3 and 6 months and is lower at 12 months:
   −0.156 [−0.242, −0.066]. It does beat aggregates at finding the same person again:
   top-1 0.134 vs 0.095.

Both runs stopped at the 40-epoch cap with validation loss still falling (combined: 5.555 →
5.435 over the last 10 epochs), so neither is fully converged. The combined run took 2.2× more
steps per epoch.

**Decision:** keep v2 for the twin. Revisit the combined data after the pooling change
below. Pooling per category keeps salary apart from card spending, so the extra people might
then add to the signal rather than dilute it; this is untested.

## Next step: pooling

The diagnosis points at one change: pool encoder states per category (concatenate a mean
per category, or learn attention weights over events) instead of one mean over all
events. Over salary events alone, that already ties raw aggregates (0.855 vs 0.864 at 3
months, 1.000 at 12).

Even then, expect a tie rather than a win on this data. Sequence models earn their keep
on order and regime change ("income dropped three months ago"), and this ledger is
stationary per person with i.i.d. noise, so per-category means and spreads are close to
sufficient statistics.

## What the twin gets

`outputs/profile_fields_P00001.json` (Alexia, as of 2025-12-31, 12 months of history):

| Row | Value | Provenance | Confidence |
|---|---|---|---|
| Regular monthly income | CHF 1,199 / month | account | 1.00 |
| Fixed monthly costs | CHF 1,350 / month | account | 1.00 |
| Variable everyday spending | CHF 620 / month | account | 0.98 |
| Month-to-month income variation | ±8% (regular) | account | 0.99 |
| Irregular income (learned) | Unlikely (4%) | learned-model | 0.96 |

- **Confidence** always means the probability that the displayed statement is right:
  for an amount, that the long-run value lies within ±10% of it; for a yes/no row, that
  the yes/no is correct.
- **The learned row** only gets its own probability as confidence if it beat the
  population rate on held-out profiles (paired bootstrap, Brier score). The v2 probe
  does, so Alexia's row carries 0.96. The v1 probe did not, so its row showed "no
  held-out skill" with the population rate's 0.91.
- **`personal_share`** (0.87 for Alexia) is how much of each amount comes from her own
  months rather than the population prior. It is the overview's "how much of the profile
  is the person's own data", computed rather than asserted.
- **`simulation_inputs`** maps onto `starter-kit/financial_twin.py`:
  `monthly_income_chf` 1,198.81, `monthly_expenses_chf` 1,969.51, and `income_variation`
  0.081 for the Monte Carlo band. The source of `income_variation` is chosen by rule: the
  learned estimate (6.0% for Alexia) is used only if its probe beat raw aggregates on
  held-out profiles. It still does not, so the field carries `"account"`.
- **`one_off_events`** lists Alexia's observed rate next to the population rate. In this
  ledger, tuition and bonus eligibility are personal, while travel and unexpected
  expenses are not (see the adaptation table). For those two, the Monte Carlo should
  sample at the population rate.

Provenance uses `account` for ledger-derived rows. That is the tag the plan says the demo
already uses; the overview calls it `transaction`. `twin-demo/index.html`, the plan's
integration target, is not in this repository, so the JSON file is the hand-off: each
row has `label`, `display`, `provenance`, `confidence`, `confidence_label`,
`last_updated`, `method` and `feeds`, ready to map onto the `renderProfile()` list.

## Against the plan's verification list (section 5)

| Criterion | v1 (plan tokenizer) | v2 (+ relative token) |
|---|---|---|
| Trains without errors | Yes | Yes; 20 unit tests, including a one-batch overfit |
| Real loss decrease below population frequencies | Yes | Yes, on all three fields |
| Non-degenerate embeddings | Partly: 1.6 effective dimensions | Partly: 2.9 effective dimensions |
| Probe beats the population rate | No | Yes, at 12 months |
| Probe beats the naive baseline | **No** | **No**, though the gap narrowed at 12 months (−0.81 → −0.45 PR-AUC) |

On the plan's first open question, this evidence still points toward demoing the
interpretable layer and presenting the encoder as a measured production direction, with
the pooling change above as its next step.

## Limits and responsible use

- Synthetic data only. No real transaction data is read anywhere, from UBS or elsewhere.
- The test set has 241 profiles and 21 positives, so intervals are wide. They are
  reported rather than hidden.
- v2 was designed after seeing v1's test results. The diagnosis that motivated it
  trains nothing, but the v2 numbers are not a pre-registered test. Both versions are
  reported in full.
- The relative amount compares each event only with events in the same window, all
  dated before the as-of date, so it uses no future information.
- The combined-data comparison was set up before training: same split, masks, probes and
  settings, one seed. It was not tuned after seeing its results.
- Employment status is used only to check embedding quality. It is never inferred into
  a profile field. No sensitive characteristic is inferred from transactions.
- The outputs are inputs to a simulation, not forecasts, not recommendations and not
  financial advice. The deterministic engine stays the only thing that projects money.

## Files

| Path | Role |
|---|---|
| `run_pipeline.py` | Command-line entry point for all steps; `--data starter` (default) or `combined` |
| `persona_encoder/config.py` | Every tunable number, with its reason; `relative_amount` switches v1/v2 |
| `persona_encoder/data.py` | Ledger loading, profile split (per source, so adding pragmatiq leaves ours unchanged), fast per-person windows |
| `persona_encoder/tokenizer.py` | Category, amount bucket, log recency, calendar month, relative amount |
| `persona_encoder/model.py` | Tiny transformer, masking, padding |
| `persona_encoder/train.py` | Masked-event pretraining and the frequency baseline |
| `persona_encoder/features.py` | Raw aggregates (baseline) and the interpretable layer |
| `persona_encoder/evaluate.py` | Probes, bootstrap, embedding checks, diagnosis, cold start, `results.md`; `compare_encoders` for two encoders on the same people |
| `persona_encoder/export.py` | Profile rows and simulation inputs |
| `persona_encoder/facts.py` | The dataset measurements behind each adaptation |
| `outputs/` | `data_facts.json`, `pretraining.json`, `evaluation.json`, `results.md`, `profile_fields_P00001.json`; `v1_plan_tokenizer/` holds the plan-literal run; `combined/` holds the starter kit + pragmatiq run (`results.md` for our test people, `results_pragmatiq.md`, `comparison_with_starter_only.md`); `*.pt` checkpoints are git-ignored and rebuilt by `pretrain` |

## Attribution

Based on the original AI Financial Twin concept, innovation framework and synthetic data
methodology conceived and developed by Stefania Stan. The challenge materials restrict
reuse, adaptation and redistribution; check what authorisation is needed before
publishing work derived from them.

The architectural idea draws on the PRAGMA paper (arXiv:2604.08649) and the open-source
[`dynamiq-ai/pragmatiq`](https://github.com/dynamiq-ai/pragmatiq) library (Apache-2.0).
None of their model code or trained weights is used here: the encoder is reimplemented from
scratch at hackathon scale. The combined run (`--data combined`) trains on people produced by
pragmatiq's synthetic-data generator, commit `eb6928c`; see
[`../unified-data`](../unified-data/README.md).
