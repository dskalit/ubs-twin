# Does training on pragmatiq people help our users?

`starter kit only` is outputs/encoder.pt (trained on 719 starter-kit profiles). `starter kit + pragmatiq` is outputs/combined/encoder.pt (trained on 1565 profiles: 719 starter_kit, 846 pragmatiq). Same architecture, tokenizer and training settings; only the training people differ.

Same 241 held-out starter-kit profiles (21 positive) and the same 959 starter-kit profiles to fit each probe. 95 % paired bootstrap intervals in brackets.

## Masked-event prediction on starter-kit validation windows

Identical windows and masks for both encoders (lower cross-entropy is better).

| Encoder | category CE | amount CE | relative CE | category acc | amount acc | relative acc |
|---|---|---|---|---|---|---|
| starter kit only | 1.347 | 1.551 | 1.899 | 0.501 | 0.362 | 0.285 |
| starter kit + pragmatiq | 1.494 | 1.536 | 1.855 | 0.476 | 0.389 | 0.333 |

## Embedding checks (12 months of history)

| Encoder | Neighbours sharing employment (10-NN) | Self-retrieval top-1 | Self-retrieval top-5 | Participation ratio (of 64) |
|---|---|---|---|---|
| starter kit only | 0.460 (chance 0.375) | 0.033 | 0.137 | 2.9 |
| starter kit + pragmatiq | 0.437 (chance 0.375) | 0.058 | 0.154 | 4.4 |

## Probe: irregular income (PR-AUC)

### 3 months of history

Reference: raw aggregates (gbt) 0.819 [0.658, 0.947]; population rate 0.087.

| Pooling, probe | starter kit only | starter kit + pragmatiq | Difference |
|---|---|---|---|
| mean over all events, gbt | 0.109 [0.064, 0.218] | 0.081 [0.050, 0.139] | -0.028 [-0.112, +0.017] (no clear difference) |
| mean over all events, logreg | 0.228 [0.118, 0.427] | 0.145 [0.064, 0.281] | -0.084 [-0.261, +0.033] (no clear difference) |
| mean over salary events, gbt | 0.755 [0.563, 0.901] | 0.616 [0.413, 0.794] | -0.139 [-0.342, +0.066] (no clear difference) |
| mean over salary events, logreg | 0.855 [0.698, 0.969] | 0.847 [0.703, 0.957] | -0.008 [-0.100, +0.072] (no clear difference) |
| starter kit + pragmatiq mean/gbt vs raw aggregates | | | -0.738 [-0.861, -0.585] (lower) |

### 6 months of history

Reference: raw aggregates (gbt) 0.971 [0.904, 1.000]; population rate 0.087.

| Pooling, probe | starter kit only | starter kit + pragmatiq | Difference |
|---|---|---|---|
| mean over all events, gbt | 0.153 [0.084, 0.297] | 0.209 [0.102, 0.366] | +0.056 [-0.086, +0.186] (no clear difference) |
| mean over all events, logreg | 0.422 [0.229, 0.618] | 0.326 [0.169, 0.544] | -0.096 [-0.296, +0.121] (no clear difference) |
| mean over salary events, gbt | 0.898 [0.788, 0.973] | 0.851 [0.705, 0.954] | -0.047 [-0.169, +0.059] (no clear difference) |
| mean over salary events, logreg | 0.961 [0.886, 1.000] | 0.941 [0.860, 0.993] | -0.020 [-0.091, +0.049] (no clear difference) |
| starter kit + pragmatiq mean/gbt vs raw aggregates | | | -0.762 [-0.881, -0.604] (lower) |

### 12 months of history

Reference: raw aggregates (gbt) 1.000 [1.000, 1.000]; population rate 0.087.

| Pooling, probe | starter kit only | starter kit + pragmatiq | Difference |
|---|---|---|---|
| mean over all events, gbt | 0.554 [0.344, 0.757] | 0.334 [0.153, 0.544] | -0.219 [-0.488, +0.082] (no clear difference) |
| mean over all events, logreg | 0.659 [0.450, 0.839] | 0.559 [0.344, 0.767] | -0.100 [-0.318, +0.117] (no clear difference) |
| mean over salary events, gbt | 1.000 [1.000, 1.000] | 0.961 [0.873, 1.000] | -0.039 [-0.127, +0.000] (no clear difference) |
| mean over salary events, logreg | 1.000 [1.000, 1.000] | 0.996 [0.981, 1.000] | -0.004 [-0.019, +0.000] (no clear difference) |
| starter kit + pragmatiq mean/gbt vs raw aggregates | | | -0.666 [-0.847, -0.456] (lower) |

