"""The plan's verification checklist (section 5), run on profiles the encoder never saw.

    real loss decrease          pretraining report (train.py) vs population frequencies
    non-degenerate embeddings   embedding_checks: spectrum, neighbours, self-retrieval
    probe vs naive baseline     probe_comparison: same probe on embedding vs raw aggregates
    fallback layer              cold_start_check: interpretable estimates vs next year's actuals

Probe task: will this person's regular income vary by more than IRREGULAR_INCOME_CV
(coefficient of variation) over the 12 months after the cut? That variation is the
income noise the twin's Monte Carlo band samples, so the probe estimates a simulation
input, never an outcome.
"""
from __future__ import annotations

import numpy as np
import torch
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from . import config
from .data import EventStore
from .features import aggregate_features, estimate_level, fit_priors, group_series, recency_weights
from .model import PersonaEncoder, pad_batch
from .train import score_masked, validation_batches

METRICS = ("roc_auc", "pr_auc", "brier")
PROBES = ("gbt", "logreg")  # gbt is primary: the plan's first option and PRAGMA's default probe
COMPARISONS = (("embedding/gbt", "aggregates/gbt"), ("both/gbt", "aggregates/gbt"),
               ("embedding/logreg", "aggregates/logreg"), ("both/logreg", "aggregates/logreg"),
               ("embedding/gbt", "prior"))  # does the learned row beat the population rate at all?


@torch.no_grad()
def embed(model: PersonaEncoder, store: EventStore, pids, end_month: int, n_months: int, device,
          max_events: int, batch_size: int = 128) -> np.ndarray:
    model.eval()
    chunks = []
    for i in range(0, len(pids), batch_size):
        tokens, pad = pad_batch([store.tokens(p, end_month, n_months) for p in pids[i:i + batch_size]], max_events)
        chunks.append(model.embed(tokens.to(device), pad.to(device)).cpu().numpy())
    return np.concatenate(chunks)


def income_variation(store: EventStore, pids, cut_month: int, label_months: int = config.LABEL_MONTHS) -> np.ndarray:
    """Coefficient of variation of monthly regular income over the months after the cut."""
    m = np.stack([group_series(store, p, cut_month + label_months, label_months, "income") for p in pids])
    return m.std(axis=1, ddof=1) / m.mean(axis=1)


def make_probe(kind: str):
    if kind == "gbt":
        return HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_depth=3,
                                              l2_regularization=1.0, random_state=config.SEED)
    if kind == "logreg":
        return make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=5000))
    raise ValueError(kind)


def fit_learned_probe(model, mcfg, store, splits, n_months, device):
    """The probe that becomes the profile's learned-model field, and the mean income
    variation of each class (to turn its probability into a simulation input)."""
    cut = store.month_index(config.CUT_MONTH)
    fit_ids = splits["train"] + splits["val"]
    cv = income_variation(store, fit_ids, cut)
    y = (cv > config.IRREGULAR_INCOME_CV).astype(int)
    probe = make_probe("gbt").fit(embed(model, store, fit_ids, cut, n_months, device, mcfg.max_events), y)
    return probe, {"irregular": float(cv[y == 1].mean()), "regular": float(cv[y == 0].mean()),
                   "base_rate": float(y.mean())}


def _metrics(y, p) -> dict:
    return {"roc_auc": roc_auc_score(y, p), "pr_auc": average_precision_score(y, p), "brier": brier_score_loss(y, p)}


def _ci(values) -> list[float]:
    return [float(np.percentile(values, 2.5)), float(np.percentile(values, 97.5))]


def bootstrap(y, preds: dict, pairs, rounds: int = config.BOOTSTRAP_ROUNDS, seed: int = config.SEED):
    """Point metrics with 95 % percentile intervals, and paired intervals for differences."""
    rng = np.random.default_rng(seed)
    draws = {k: {m: [] for m in METRICS} for k in preds}
    for _ in range(rounds):
        idx = rng.integers(0, len(y), len(y))
        if y[idx].min() == y[idx].max():
            continue
        for k, p in preds.items():
            for m, v in _metrics(y[idx], p[idx]).items():
                draws[k][m].append(v)
    point = {k: _metrics(y, p) for k, p in preds.items()}
    scores = {k: {m: {"value": float(point[k][m]), "ci95": _ci(draws[k][m])} for m in METRICS} for k in preds}
    comparisons = {f"{a} vs {b}": {m: {"difference": float(point[a][m] - point[b][m]),
                                       "ci95": _ci(np.subtract(draws[a][m], draws[b][m]))} for m in METRICS}
                   for a, b in pairs}
    return scores, comparisons


def probe_comparison(model, mcfg, store, splits, device, log=print) -> dict:
    cut = store.month_index(config.CUT_MONTH)
    fit_ids, test_ids = splits["train"] + splits["val"], splits["test"]
    cv_fit, cv_test = income_variation(store, fit_ids, cut), income_variation(store, test_ids, cut)
    y_fit = (cv_fit > config.IRREGULAR_INCOME_CV).astype(int)
    y_test = (cv_test > config.IRREGULAR_INCOME_CV).astype(int)
    out = {
        "task": f"regular income varies by more than {config.IRREGULAR_INCOME_CV:.0%} (CV) in the "
                f"{config.LABEL_MONTHS} months after {config.CUT_MONTH}",
        "fit_profiles": len(fit_ids), "fit_positives": int(y_fit.sum()),
        "test_profiles": len(test_ids), "test_positives": int(y_test.sum()),
        "by_history": {},
    }
    for h in config.HISTORY_MONTHS:
        emb = {"fit": embed(model, store, fit_ids, cut, h, device, mcfg.max_events),
               "test": embed(model, store, test_ids, cut, h, device, mcfg.max_events)}
        agg = {"fit": aggregate_features(store, fit_ids, cut, h).to_numpy(),
               "test": aggregate_features(store, test_ids, cut, h).to_numpy()}
        feature_sets = {"aggregates": agg, "embedding": emb,
                        "both": {s: np.hstack([agg[s], emb[s]]) for s in ("fit", "test")}}
        preds = {"prior": np.full(len(test_ids), y_fit.mean())}
        for name, X in feature_sets.items():
            for kind in PROBES:
                preds[f"{name}/{kind}"] = make_probe(kind).fit(X["fit"], y_fit).predict_proba(X["test"])[:, 1]
        scores, comparisons = bootstrap(y_test, preds, COMPARISONS)
        out["by_history"][str(h)] = {"scores": scores, "comparisons": comparisons}
        log(f"{h:2d} months  PR-AUC  aggregates {scores['aggregates/gbt']['pr_auc']['value']:.3f}  "
            f"embedding {scores['embedding/gbt']['pr_auc']['value']:.3f}  "
            f"both {scores['both/gbt']['pr_auc']['value']:.3f}  (prior {scores['prior']['pr_auc']['value']:.3f})")
    return out


def _standardized(fit: np.ndarray, test: np.ndarray) -> np.ndarray:
    sd = fit.std(axis=0)
    sd[sd == 0] = 1.0
    return (test - fit.mean(axis=0)) / sd


def _cosine(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    a = a / np.linalg.norm(a, axis=1, keepdims=True).clip(1e-12)
    b = b / np.linalg.norm(b, axis=1, keepdims=True).clip(1e-12)
    return a @ b.T


def knn_purity(x: np.ndarray, labels: np.ndarray, k: int = 10) -> float:
    """Share of each profile's k nearest neighbours that have the same label."""
    s = _cosine(x, x)
    np.fill_diagonal(s, -np.inf)
    neighbours = np.argsort(-s, axis=1)[:, :k]
    return float((labels[neighbours] == labels[:, None]).mean())


def self_retrieval(first: np.ndarray, second: np.ndarray) -> dict:
    """Is a person's first-half-year vector closest to their own second-half-year vector?"""
    s = _cosine(first, second)
    rank = (s > np.diag(s)[:, None]).sum(axis=1)
    return {"top1": float((rank == 0).mean()), "top5": float((rank < 5).mean())}


def spectrum(x: np.ndarray) -> dict:
    eig = np.clip(np.linalg.eigvalsh(np.cov(x, rowvar=False)), 0, None)
    return {"dims": int(x.shape[1]), "participation_ratio": float(eig.sum() ** 2 / (eig ** 2).sum()),
            "top_component_share": float(eig.max() / eig.sum())}


def embedding_checks(model, mcfg, store, splits, profiles, device) -> dict:
    """Employment status is a survey field the encoder never sees: if similar personas
    land near each other, their neighbours should share it more often than chance."""
    cut = store.month_index(config.CUT_MONTH)
    fit_ids, test_ids = splits["train"] + splits["val"], splits["test"]

    def views(end_month, n_months):
        e_fit, e_test = (embed(model, store, ids, end_month, n_months, device, mcfg.max_events)
                         for ids in (fit_ids, test_ids))
        a_fit, a_test = (aggregate_features(store, ids, end_month, n_months).to_numpy() for ids in (fit_ids, test_ids))
        return {"embedding": _standardized(e_fit, e_test), "aggregates": _standardized(a_fit, a_test), "raw": e_test}

    year, first, second = views(cut, 12), views(cut - 6, 6), views(cut, 6)
    status = profiles.loc[test_ids, "employment_status"].to_numpy()
    chance = float(sum(np.mean(status == s) ** 2 for s in np.unique(status)))
    return {
        "test_profiles": len(test_ids),
        "spectrum_12_months": spectrum(year["raw"]),
        "employment_status_knn10_purity": {"embedding": knn_purity(year["embedding"], status),
                                           "aggregates": knn_purity(year["aggregates"], status), "chance": chance},
        "self_retrieval_first_to_second_half_year": {
            "embedding": self_retrieval(first["embedding"], second["embedding"]),
            "aggregates": self_retrieval(first["aggregates"], second["aggregates"]),
            "chance": {"top1": 1 / len(test_ids), "top5": 5 / len(test_ids)}},
    }


@torch.no_grad()
def _salary_event_states(model, store, pids, end_month, n_months, device, max_events) -> np.ndarray:
    """Mean encoder state over a person's salary events only (instead of over all events)."""
    salary = store.tokenizer.category_id("salary_or_support")
    out = []
    for i in range(0, len(pids), 128):
        tokens, pad = pad_batch([store.tokens(p, end_month, n_months) for p in pids[i:i + 128]], max_events)
        keep = ((tokens[..., 0] == salary) & ~pad).unsqueeze(-1).float()
        states = model(tokens.to(device), pad.to(device)).cpu()
        out.append(((states * keep).sum(1) / keep.sum(1).clamp(min=1.0)).numpy())
    return np.concatenate(out)


def _salary_bucket_stats(store, pids, end_month, n_months, column: int = 1) -> np.ndarray:
    """No model: how many distinct buckets the salary tokens use in one token column
    (1 = magnitude bucket, 4 = relative amount), and their spread."""
    salary = store.tokenizer.category_id("salary_or_support")
    rows = []
    for p in pids:
        tokens = store.tokens(p, end_month, n_months)
        buckets = tokens[tokens[:, 0] == salary, column]
        rows.append([len(np.unique(buckets)), buckets.std()])
    return np.asarray(rows, dtype=float)


def where_the_signal_goes(model, mcfg, store, splits, device) -> dict:
    """Post-hoc diagnosis of the probe result: how much irregular-income signal survives
    tokenization (bucket statistics, no model), and how much survives pooling (encoder
    states averaged over salary events only, instead of over all events)."""
    model.eval()
    cut = store.month_index(config.CUT_MONTH)
    fit_ids, test_ids = splits["train"] + splits["val"], splits["test"]
    y_fit = (income_variation(store, fit_ids, cut) > config.IRREGULAR_INCOME_CV).astype(int)
    y_test = (income_variation(store, test_ids, cut) > config.IRREGULAR_INCOME_CV).astype(int)
    out = {}
    for h in (3, 12):
        variants = {
            "salary amount buckets, no model": (_salary_bucket_stats(store, fit_ids, cut, h),
                                                _salary_bucket_stats(store, test_ids, cut, h)),
            "salary relative-amount tokens, no model": (_salary_bucket_stats(store, fit_ids, cut, h, column=4),
                                                        _salary_bucket_stats(store, test_ids, cut, h, column=4)),
            "encoder states over salary events only": (
                _salary_event_states(model, store, fit_ids, cut, h, device, mcfg.max_events),
                _salary_event_states(model, store, test_ids, cut, h, device, mcfg.max_events)),
        }
        out[str(h)] = {name: {kind: float(average_precision_score(
                           y_test, make_probe(kind).fit(x_fit, y_fit).predict_proba(x_test)[:, 1]))
                              for kind in PROBES}
                       for name, (x_fit, x_test) in variants.items()}
    return out


def cold_start_check(store, splits) -> dict:
    """How close is each estimate of monthly variable spending to the next year's actual mean?"""
    cut = store.month_index(config.CUT_MONTH)
    fit_ids, test_ids = splits["train"] + splits["val"], splits["test"]
    prior = fit_priors(store, fit_ids, cut)["variable_spending"]
    actual = np.array([group_series(store, p, cut + config.LABEL_MONTHS, config.LABEL_MONTHS,
                                    "variable_spending").mean() for p in test_ids])
    mae = lambda estimate: float(np.mean(np.abs(np.asarray(estimate) - actual)))
    out = {"target": f"mean monthly variable spending in the {config.LABEL_MONTHS} months after {config.CUT_MONTH}",
           "prior": {"population_mean_chf": prior.mean, "prior_months": prior.prior_months},
           "population_mean_mae": mae(np.full(len(actual), prior.mean)), "by_history": {}}
    for h in config.HISTORY_MONTHS:
        series = [group_series(store, p, cut, h, "variable_spending") for p in test_ids]
        estimates = [estimate_level(s, prior) for s in series]
        out["by_history"][str(h)] = {
            "own_mean_mae": mae([s.mean() for s in series]),
            "recency_weighted_mae": mae([np.average(s, weights=recency_weights(h)) for s in series]),
            "interpretable_layer_mae": mae([e["value"] for e in estimates]),
            "personal_share": estimates[0]["personal_share"],
        }
    return out


POOLINGS = {"mean": "mean over all events", "salary": "mean over salary events"}


def compare_encoders(encoders: dict, splits: dict, profiles, tcfg: config.TrainConfig, device, log=print) -> dict:
    """Two encoders, same profiles, same questions. `encoders` maps a name to (model,
    model config, EventStore built with that model's tokenizer); the first is the
    baseline. Differences are paired bootstrap intervals on the same test profiles."""
    base, new = list(encoders)
    store0 = encoders[base][2]
    cut = store0.month_index(config.CUT_MONTH)
    fit_ids, test_ids = splits["train"] + splits["val"], splits["test"]
    y_fit = (income_variation(store0, fit_ids, cut) > config.IRREGULAR_INCOME_CV).astype(int)
    y_test = (income_variation(store0, test_ids, cut) > config.IRREGULAR_INCOME_CV).astype(int)
    out = {"encoders": list(encoders), "fit_profiles": len(fit_ids), "test_profiles": len(test_ids),
           "test_positives": int(y_test.sum()), "masked_events": {}, "embedding_checks": {}, "by_history": {}}
    for name, (model, mcfg, store) in encoders.items():
        _, batches = validation_batches(store, splits["val"], mcfg, tcfg)
        out["masked_events"][name] = score_masked(model, batches, device)
        out["embedding_checks"][name] = embedding_checks(model, mcfg, store, splits, profiles, device)
    pairs = [(f"{new}/{pool}/{kind}", f"{base}/{pool}/{kind}") for pool in POOLINGS for kind in PROBES]
    pairs.append((f"{new}/mean/gbt", "aggregates/gbt"))
    for h in config.HISTORY_MONTHS:
        preds = {"prior": np.full(len(test_ids), y_fit.mean())}
        agg_fit, agg_test = (aggregate_features(store0, ids, cut, h).to_numpy() for ids in (fit_ids, test_ids))
        preds["aggregates/gbt"] = make_probe("gbt").fit(agg_fit, y_fit).predict_proba(agg_test)[:, 1]
        for name, (model, mcfg, store) in encoders.items():
            model.eval()
            features = {
                "mean": (embed(model, store, fit_ids, cut, h, device, mcfg.max_events),
                         embed(model, store, test_ids, cut, h, device, mcfg.max_events)),
                "salary": (_salary_event_states(model, store, fit_ids, cut, h, device, mcfg.max_events),
                           _salary_event_states(model, store, test_ids, cut, h, device, mcfg.max_events)),
            }
            for pool, (x_fit, x_test) in features.items():
                for kind in PROBES:
                    preds[f"{name}/{pool}/{kind}"] = make_probe(kind).fit(x_fit, y_fit).predict_proba(x_test)[:, 1]
        scores, comparisons = bootstrap(y_test, preds, pairs)
        out["by_history"][str(h)] = {"scores": scores, "comparisons": comparisons}
        log(f"{h:2d} months  PR-AUC (mean pooling, gbt)  {base} {scores[f'{base}/mean/gbt']['pr_auc']['value']:.3f}  "
            f"{new} {scores[f'{new}/mean/gbt']['pr_auc']['value']:.3f}  "
            f"aggregates {scores['aggregates/gbt']['pr_auc']['value']:.3f}")
    return out


def render_comparison(comparison: dict, title: str, notes: list[str]) -> str:
    base, new = comparison["encoders"]
    lines = [f"# {title}", "", *notes, "",
             f"Same {comparison['test_profiles']} held-out starter-kit profiles ({comparison['test_positives']} "
             f"positive) and the same {comparison['fit_profiles']} starter-kit profiles to fit each probe. "
             "95 % paired bootstrap intervals in brackets.", "",
             "## Masked-event prediction on starter-kit validation windows", "",
             "Identical windows and masks for both encoders (lower cross-entropy is better).", ""]
    fields = [f for f in ("category", "amount", "relative") if f"{f}_ce" in comparison["masked_events"][base]]
    lines += ["| Encoder | " + " | ".join(f"{f} CE" for f in fields) + " | " + " | ".join(f"{f} acc" for f in fields)
              + " |", "|---" * (1 + 2 * len(fields)) + "|"]
    for name, row in comparison["masked_events"].items():
        lines.append(f"| {name} | " + " | ".join(f"{row[f'{f}_ce']:.3f}" for f in fields) + " | "
                     + " | ".join(f"{row[f'{f}_acc']:.3f}" for f in fields) + " |")
    lines += ["", "## Embedding checks (12 months of history)", "",
              "| Encoder | Neighbours sharing employment (10-NN) | Self-retrieval top-1 | Self-retrieval top-5 | "
              "Participation ratio (of 64) |", "|---|---|---|---|---|"]
    for name, checks in comparison["embedding_checks"].items():
        knn, ret = checks["employment_status_knn10_purity"], checks["self_retrieval_first_to_second_half_year"]
        lines.append(f"| {name} | {knn['embedding']:.3f} (chance {knn['chance']:.3f}) | {ret['embedding']['top1']:.3f} | "
                     f"{ret['embedding']['top5']:.3f} | {checks['spectrum_12_months']['participation_ratio']:.1f} |")
    lines += ["", "## Probe: irregular income (PR-AUC)", ""]
    for h, block in comparison["by_history"].items():
        s, c = block["scores"], block["comparisons"]
        lines += [f"### {h} months of history", "",
                  f"Reference: raw aggregates (gbt) {_fmt(s['aggregates/gbt']['pr_auc'])}; "
                  f"population rate {s['prior']['pr_auc']['value']:.3f}.", "",
                  f"| Pooling, probe | {base} | {new} | Difference |", "|---|---|---|---|"]
        for pool, label in POOLINGS.items():
            for kind in PROBES:
                a, b = f"{new}/{pool}/{kind}", f"{base}/{pool}/{kind}"
                lines.append(f"| {label}, {kind} | {_fmt(s[b]['pr_auc'])} | {_fmt(s[a]['pr_auc'])} | "
                             f"{_fmt_diff(c[f'{a} vs {b}']['pr_auc'])} |")
        lines.append(f"| {new} mean/gbt vs raw aggregates | | | "
                     f"{_fmt_diff(c[f'{new}/mean/gbt vs aggregates/gbt']['pr_auc'])} |")
        lines.append("")
    return "\n".join(lines) + "\n"


# --- report ------------------------------------------------------------------------

def _fmt(metric: dict) -> str:
    lo, hi = metric["ci95"]
    return f"{metric['value']:.3f} [{lo:.3f}, {hi:.3f}]"


def _fmt_diff(metric: dict) -> str:
    lo, hi = metric["ci95"]
    verdict = "higher" if lo > 0 else "lower" if hi < 0 else "no clear difference"
    return f"{metric['difference']:+.3f} [{lo:+.3f}, {hi:+.3f}] ({verdict})"


def render_results(pretraining: dict, evaluation: dict) -> str:
    ref, best = pretraining["frequency_baseline_validation"], pretraining["best_validation"]
    checks, probe, cold = evaluation["embedding_checks"], evaluation["probe"], evaluation["cold_start"]
    knn, ret = checks["employment_status_knn10_purity"], checks["self_retrieval_first_to_second_half_year"]
    fields = [f for f in ("category", "amount", "relative") if f"{f}_ce" in best]
    lines = [
        "# Persona encoder: results", "",
        f"Generated by `run_pipeline.py` (seed {config.SEED}, device `{pretraining['device']}`). "
        "Every number is on synthetic profiles.", "",
        "## 1. Pretraining: does the loss fall below what population frequencies give?", "",
        f"{pretraining['parameters']:,} parameters, {pretraining['train_profiles']} training profiles, "
        f"best epoch {pretraining['best_epoch']} of {len(pretraining['history'])}. Scored on "
        f"{pretraining['validation_windows']} fixed masked windows from validation profiles.", "",
        "| Predictor | " + " | ".join(f"{f.capitalize()} CE" for f in fields) + " | "
        + " | ".join(f"{f.capitalize()} accuracy" for f in fields) + " |",
        "|---" * (1 + 2 * len(fields)) + "|",
        *(f"| {name} | " + " | ".join(f"{row[f'{f}_ce']:.3f}" for f in fields) + " | "
          + " | ".join(f"{row[f'{f}_acc']:.3f}" for f in fields) + " |"
          for name, row in (("Population frequencies", ref), ("Encoder", best))), "",
        f"## 2. Embedding checks ({checks['test_profiles']} test profiles)", "",
        "| Check | Encoder embedding | Raw aggregates | Chance |", "|---|---|---|---|",
        f"| Neighbours sharing employment status (10-NN) | {knn['embedding']:.3f} | {knn['aggregates']:.3f} | "
        f"{knn['chance']:.3f} |",
        f"| Same person found from the other half-year, top-1 | {ret['embedding']['top1']:.3f} | "
        f"{ret['aggregates']['top1']:.3f} | {ret['chance']['top1']:.3f} |",
        f"| Same person found from the other half-year, top-5 | {ret['embedding']['top5']:.3f} | "
        f"{ret['aggregates']['top5']:.3f} | {ret['chance']['top5']:.3f} |", "",
        f"Spectrum of the 12-month embeddings: participation ratio "
        f"{checks['spectrum_12_months']['participation_ratio']:.1f} of {checks['spectrum_12_months']['dims']} "
        f"dimensions; the top component holds {checks['spectrum_12_months']['top_component_share']:.0%} of the variance.", "",
        f"## 3. Probe: {probe['task']}", "",
        f"Fit on {probe['fit_profiles']} profiles ({probe['fit_positives']} positive), tested on "
        f"{probe['test_profiles']} held-out profiles ({probe['test_positives']} positive). "
        "95 % bootstrap intervals in brackets.", "",
    ]
    for h, block in probe["by_history"].items():
        lines += [f"### {h} months of history", "", "| Probe | ROC-AUC | PR-AUC | Brier |", "|---|---|---|---|"]
        for name, s in block["scores"].items():
            lines.append(f"| {name} | {_fmt(s['roc_auc'])} | {_fmt(s['pr_auc'])} | {s['brier']['value']:.4f} |")
        lines += ["", "| Paired difference | ROC-AUC | PR-AUC |", "|---|---|---|"]
        for name, c in block["comparisons"].items():
            lines.append(f"| {name} | {_fmt_diff(c['roc_auc'])} | {_fmt_diff(c['pr_auc'])} |")
        lines.append("")
    lines += ["### Where the signal goes (post-hoc diagnosis, PR-AUC on the same test profiles)", "",
              "| History | Input to the probe | Logistic regression | Gradient-boosted trees |", "|---|---|---|---|"]
    for h, variants in evaluation["diagnosis"].items():
        for name, score in variants.items():
            lines.append(f"| {h} months | {name} | {score['logreg']:.3f} | {score['gbt']:.3f} |")
    lines += [
        "", "## 4. Interpretable layer: cold start", "",
        f"Mean absolute error (CHF) against the {cold['target']}. Population mean alone: "
        f"{cold['population_mean_mae']:.1f}. The prior weighs as much as "
        f"{cold['prior']['prior_months']:.1f} months of a person's own data.", "",
        "| History | Own mean | Recency-weighted | Interpretable layer | Personal share |", "|---|---|---|---|---|",
    ]
    for h, row in cold["by_history"].items():
        lines.append(f"| {h} months | {row['own_mean_mae']:.1f} | {row['recency_weighted_mae']:.1f} | "
                     f"{row['interpretable_layer_mae']:.1f} | {row['personal_share']:.2f} |")
    return "\n".join(lines) + "\n"
