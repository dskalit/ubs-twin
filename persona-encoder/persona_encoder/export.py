"""One profile's outputs as provenance-tagged rows for the twin's "You" tab (plan section 3.3).

Every row carries provenance, confidence and last_updated, as project-overview.md
section 4 requires. Provenance values used here:

    account        derived from the person's own ledger (the overview calls this "transaction")
    learned-model  the probe on the persona-encoder embedding, new with this component

Confidence always means the probability that the displayed statement is right: for an
amount, that the long-run value lies within ±10 % of it; for a yes/no row, that the
yes/no is correct.
"""
from __future__ import annotations

import math

import numpy as np

from . import config
from .evaluate import embed, fit_learned_probe
from .features import estimate_level, fit_priors, group_series, one_off_events

HISTORY_MONTHS = 12
LEVEL_FIELDS = {  # group -> key, label, simulation input it feeds (starter-kit/financial_twin.py)
    "income": ("monthly_income_chf", "Regular monthly income", "phases[].monthly_income_chf"),
    "fixed_costs": ("monthly_fixed_costs_chf", "Fixed monthly costs", "phases[].monthly_expenses_chf (part)"),
    "variable_spending": ("monthly_variable_spending_chf", "Variable everyday spending",
                          "phases[].monthly_expenses_chf (part)"),
}


def _confidence_label(confidence: float) -> str:
    return "high" if confidence >= 0.9 else "medium" if confidence >= 0.6 else "low"


def _round(value, digits=2):
    return None if value is None else round(value, digits)


def _normal_cdf(z: float) -> float:
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def build_profile_document(pid, model, mcfg, store, splits, profiles, evaluation, device) -> dict:
    if pid not in store.profiles:
        raise KeyError(f"unknown profile {pid}")
    n_months = HISTORY_MONTHS
    cut = store.month_index(config.CUT_MONTH)
    as_of = store.month_end_date(cut)
    fit_ids = splits["train"] + splits["val"]
    priors = fit_priors(store, fit_ids, cut)

    def row(key, label, value, display, provenance, confidence, method, feeds, **extra):
        return {"key": key, "label": label, "value": value, "display": display, "provenance": provenance,
                "confidence": round(confidence, 3), "confidence_label": _confidence_label(confidence),
                "last_updated": as_of, "method": method, "feeds": feeds, **extra}

    rows, levels, shares = [], {}, []
    for group, (key, label, feeds) in LEVEL_FIELDS.items():
        prior = priors[group]
        est = estimate_level(group_series(store, pid, cut, n_months, group), prior)
        levels[group] = est["value"]
        shares.append(est["personal_share"])
        rows.append(row(
            key, label, round(est["value"], 2), f"CHF {est['value']:,.0f} / month", "account", est["confidence"],
            f"Recency-weighted mean of the last {n_months} months (half-life "
            f"{config.RECENCY_HALF_LIFE_MONTHS:g} months), pulled toward the population mean of "
            f"CHF {prior.mean:,.0f}, which weighs as much as {prior.prior_months:.1f} months of own data.",
            feeds, personal_share=round(est["personal_share"], 3)))

    # Income variation from the ledger itself: the interpretable twin of the learned row.
    income = group_series(store, pid, cut, n_months, "income")
    cv = float(income.std(ddof=1) / income.mean())
    se = cv / math.sqrt(2 * (n_months - 1))  # sampling error of a coefficient of variation
    threshold = config.IRREGULAR_INCOME_CV
    regular = "irregular" if cv > threshold else "regular"
    rows.append(row(
        "income_variation", "Month-to-month income variation", round(cv, 4), f"±{cv:.0%} ({regular})", "account",
        _normal_cdf(abs(cv - threshold) / se) if se > 0 else 1.0,
        f"Coefficient of variation of the last {n_months} monthly incomes; confidence is the chance that the "
        f"{regular} call (threshold {threshold:.0%}) is right given {n_months} months.",
        "Monte Carlo income noise"))

    # The learned-model row: the probe on the encoder embedding (plan section 3.3).
    probe, class_cv = fit_learned_probe(model, mcfg, store, splits, n_months, device)
    p = float(probe.predict_proba(embed(model, store, [pid], cut, n_months, device, mcfg.max_events))[0, 1])
    expected_cv = p * class_cv["irregular"] + (1 - p) * class_cv["regular"]
    held_out = evaluation["probe"]["by_history"][str(n_months)]
    scores, prior_scores = held_out["scores"]["embedding/gbt"], held_out["scores"]["prior"]
    # A probability is only worth its own confidence if the probe beat the population rate on
    # held-out profiles (paired bootstrap of the Brier score, lower is better).
    has_skill = held_out["comparisons"]["embedding/gbt vs prior"]["brier"]["ci95"][1] < 0
    base = class_cv["base_rate"]
    rows.append(row(
        "irregular_income_probability", "Irregular income (learned)", round(p, 4),
        f"{'Likely' if p >= 0.5 else 'Unlikely'} ({p:.0%})" + ("" if has_skill else ", no held-out skill"),
        "learned-model", max(p, 1 - p) if has_skill else max(base, 1 - base),
        f"Gradient-boosted probe on the {mcfg.d_model}-dimensional persona-encoder embedding of the last "
        f"{n_months} months. On {evaluation['probe']['test_profiles']} held-out profiles: ROC-AUC "
        f"{scores['roc_auc']['value']:.3f}, PR-AUC {scores['pr_auc']['value']:.3f}, Brier "
        f"{scores['brier']['value']:.4f} against {prior_scores['brier']['value']:.4f} for the population rate."
        + ("" if has_skill else " It showed no held-out skill over the population rate, so its confidence "
                                f"is only the population rate's ({1 - base:.0%} of people have regular income)."),
        f"Monte Carlo income noise: expected variation {expected_cv:.1%} = p x {class_cv['irregular']:.1%} "
        f"+ (1 - p) x {class_cv['regular']:.1%}",
        expected_income_variation=round(expected_cv, 4), held_out_skill=has_skill))

    # Which estimate of income noise the simulation uses is decided by the held-out comparison.
    difference = held_out["comparisons"]["embedding/gbt vs aggregates/gbt"]["pr_auc"]
    learned_wins = difference["ci95"][0] > 0
    personal = one_off_events(store, [pid], cut, n_months)
    population = one_off_events(store, fit_ids, cut, n_months)
    split = next(name for name, ids in splits.items() if pid in ids)
    notes = [
        "Synthetic data only. Conditional estimates for exploring scenarios, not forecasts or advice.",
        "The learned-model row estimates an input to the simulation (income noise). The simulation engine "
        "remains the only thing that projects money.",
        "personal_share: how much of an amount comes from this person's own months rather than the "
        "population prior.",
    ]
    if split != "test":
        notes.append(f"This profile is in the {split} split, so its learned-model row is in-sample.")
    return {
        "profile_id": pid,
        "display_name": (str(profiles.loc[pid, "display_name"])
                         if "display_name" in profiles and isinstance(profiles.loc[pid, "display_name"], str) else None),
        "synthetic": True,
        "as_of": as_of,
        "history_months": n_months,
        "split": split,
        "personal_share": round(float(np.mean(shares)), 3),
        "fields": rows,
        "simulation_inputs": {
            "monthly_income_chf": round(levels["income"], 2),
            "monthly_expenses_chf": round(levels["fixed_costs"] + levels["variable_spending"], 2),
            "income_variation": round(expected_cv if learned_wins else cv, 4),
            "income_variation_source": "learned-model" if learned_wins else "account",
            "income_variation_rule": "learned-model only if its probe beat raw aggregates on held-out profiles "
                                     "(95 % paired bootstrap interval of the PR-AUC difference above zero)",
        },
        "one_off_events": {c: {"observed_per_year": round(personal[c]["per_year"], 3),
                               "observed_median_chf": _round(personal[c]["median_chf"]),
                               "population_per_year": round(population[c]["per_year"], 3),
                               "population_median_chf": _round(population[c]["median_chf"])}
                           for c in config.ONE_OFF_CATEGORIES},
        "notes": notes,
    }
