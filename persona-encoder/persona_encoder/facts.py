"""Measure the properties of the provided ledger that shaped this design.

Each entry backs one adaptation described in README.md ("How the plan was adapted").
Unlike the pipeline, this step reads both years: it describes the dataset, it does not
feed any model.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import config


def data_facts(ledger: pd.DataFrame, profiles: pd.DataFrame, data_dir=config.DATA_DIR) -> dict:
    tx = ledger.assign(month=ledger["date"].dt.to_period("M"))
    status = profiles["employment_status"]
    months = sorted(tx["month"].unique())
    per_category = tx.groupby(["profile_id", "month", "category"]).size().unstack(fill_value=0)
    month_of_year = {c: sorted(d.dt.month.unique().tolist()) for c, d in tx.groupby("category")["date"]}

    income = tx[tx["category"] == "salary_or_support"].pivot_table(
        index="profile_id", columns="month", values="amount_chf", aggfunc="sum")
    cv = income.std(axis=1) / income.mean(axis=1)
    shift = income.iloc[:, -6:].mean(axis=1) / income.iloc[:, :6].mean(axis=1) - 1

    def counts(category):
        return tx[tx["category"] == category].groupby("profile_id").size().reindex(profiles.index, fill_value=0)

    travel, surprise = counts("travel"), counts("unexpected_expense")
    travel_slots = tx.loc[tx["category"] == "travel", "month"].nunique()
    bonus = (tx[tx["category"] == "annual_bonus"].assign(year=lambda d: d["date"].dt.year)
             .groupby(["profile_id", "year"]).size().unstack(fill_value=0)
             .reindex(profiles.index, fill_value=0) > 0)
    eligible = bonus.index[status.isin(["employed", "self_employed"])]
    after = bonus.loc[eligible]
    first_year, second_year = after.columns.min(), after.columns.max()

    variable = (tx[tx["category"].isin(config.CATEGORY_GROUPS["variable_spending"])]
                .groupby(["profile_id", "month"])["amount_chf"].sum().unstack(fill_value=0).abs())
    within = variable.var(axis=1).mean()
    between = variable.mean(axis=1).var() - within / variable.shape[1]

    events = pd.read_csv(data_dir / "life-events.csv")
    balances = pd.read_csv(data_dir / "synthetic-cash-balances.csv")
    negative = balances.loc[balances["status"] != "ok", "profile_id"].unique()

    return {
        "profiles": int(len(profiles)),
        "transactions": int(len(tx)),
        "months": f"{months[0]} to {months[-1]} ({len(months)} months)",
        "events_per_profile_month": round(float(tx.groupby(["profile_id", "month"]).size().mean()), 1),
        "categories": sorted(tx["category"].unique()),
        "exactly_once_every_month": [c for c in per_category.columns if (per_category[c] == 1).all()],
        "seasonal_categories_month_of_year": {c: m for c, m in month_of_year.items() if len(m) < 12},
        "income_variation_cv_by_employment_status": (
            cv.groupby(status).describe()[["min", "50%", "max"]].round(3)
            .rename(columns={"50%": "median"}).to_dict("index")),
        "income_level_shift_last_vs_first_6_months": {
            "p01": round(float(shift.quantile(0.01)), 3), "p99": round(float(shift.quantile(0.99)), 3),
            "profiles_beyond_30_percent": int((shift.abs() > 0.3).sum())},
        "one_offs_without_personal_propensity": {
            "travel_variance_to_mean": {
                "observed": round(float(travel.var() / travel.mean()), 3),
                "if_everyone_shared_one_rate": round(1 - float(travel.mean()) / travel_slots, 3)},
            "unexpected_expense_variance_to_mean": {
                "observed": round(float(surprise.var() / surprise.mean()), 3), "if_everyone_shared_one_rate": 1.0},
            f"bonus_{second_year}_rate_among_employed_and_self_employed": {
                f"after_a_{first_year}_bonus": round(float(after.loc[after[first_year], second_year].mean()), 3),
                f"after_no_{first_year}_bonus": round(float(after.loc[~after[first_year], second_year].mean()), 3)},
        },
        "variable_spending_share_of_variance_between_people": round(float(between / (between + within)), 3),
        "life_events": {"by_status": events["status"].value_counts().to_dict(),
                        "with_cash_effect": int(events["cash_effect_chf"].notna().sum())},
        "profiles_ever_negative_cash": {"count": int(len(negative)),
                                        "by_employment_status": status.loc[negative].value_counts().to_dict()},
    }
