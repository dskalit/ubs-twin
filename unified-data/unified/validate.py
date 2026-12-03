"""Checks that the combined tables follow the common format, and a source-by-source summary."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import schema


def check(tables: dict[str, pd.DataFrame]) -> list[str]:
    """Return a list of problems; empty means the dataset follows the common format."""
    problems: list[str] = []
    for name, spec in schema.TABLES.items():
        frame = tables[name]
        if list(frame.columns) != list(spec["columns"]):
            problems.append(f"{name}: columns {list(frame.columns)} != {list(spec['columns'])}")
            continue
        optional = set(spec.get("optional", ()))
        for column, dtype in spec["columns"].items():
            values = frame[column]
            if column not in optional and values.isna().any():
                problems.append(f"{name}.{column}: {int(values.isna().sum())} missing values")
            if dtype == "date" and pd.to_datetime(values, format="%Y-%m-%d", errors="coerce").isna().any():
                problems.append(f"{name}.{column}: values that are not YYYY-MM-DD dates")
            if dtype in ("int", "float") and not pd.api.types.is_numeric_dtype(values):
                problems.append(f"{name}.{column}: not numeric")
            if dtype == "bool" and not pd.api.types.is_bool_dtype(values):
                problems.append(f"{name}.{column}: not boolean")
        if frame[spec["key"]].duplicated().any():
            problems.append(f"{name}.{spec['key']}: {int(frame[spec['key']].duplicated().sum())} duplicate ids")
    for (name, column), allowed in schema.ALLOWED_VALUES.items():
        bad = sorted(set(tables[name][column].dropna()) - set(allowed))
        if bad:
            problems.append(f"{name}.{column}: values outside the format: {bad[:10]}")

    profiles = tables["profiles"]
    known = set(profiles["profile_id"])
    for name in ("transactions", "goals", "assets", "liabilities"):
        orphans = set(tables[name]["profile_id"]) - known
        if orphans:
            problems.append(f"{name}: {len(orphans)} profile_ids not in profiles")

    tx = tables["transactions"]
    dates = pd.to_datetime(tx["date"], format="%Y-%m-%d", errors="coerce")
    if ((dates < schema.WINDOW_START) | (dates > schema.WINDOW_END)).any():
        problems.append("transactions: dates outside the 24-month window")
    income = tx["category"].isin(schema.INCOME_CATEGORIES)
    if (tx.loc[income, "amount_chf"] <= 0).any() or (tx.loc[~income, "amount_chf"] >= 0).any():
        problems.append("transactions: sign convention broken (income must be > 0, spending < 0)")
    months_seen = tx.assign(m=dates.dt.to_period("M")).groupby("profile_id")["m"].nunique()
    short = months_seen[months_seen < schema.N_MONTHS]
    if len(short):
        problems.append(f"transactions: {len(short)} profiles without activity in every month")
    if set(known) - set(tx["profile_id"]):
        problems.append("profiles without any transaction")

    cash = tables["assets"].query("asset_type == 'cash'").set_index("profile_id")["value_chf"]
    opening = profiles.set_index("profile_id")["opening_cash_chf"]
    if not np.allclose(cash.reindex(opening.index), opening, equal_nan=False):
        problems.append("assets: cash asset differs from profiles.opening_cash_chf")
    return problems


def _monthly_by_group(tx: pd.DataFrame) -> pd.DataFrame:
    group_of = {c: g for g, cats in schema.CATEGORY_GROUPS.items() for c in cats}
    sums = (tx.assign(group=tx["category"].map(group_of), month=tx["date"].str[:7])
              .groupby(["profile_id", "group", "month"])["amount_chf"].sum()
              .groupby(["profile_id", "group"]).sum() / schema.N_MONTHS)
    return sums.unstack().fillna(0.0)


def summary(tables: dict[str, pd.DataFrame], irregular_cv: float = 0.12) -> dict:
    """Per source: people, mix, activity, monthly money flows and income regularity."""
    profiles = tables["profiles"].set_index("profile_id")
    tx = tables["transactions"]
    flows = _monthly_by_group(tx)
    salary = (tx[tx["category"] == "salary_or_support"]
              .assign(month=tx["date"].str[:7]).groupby(["profile_id", "month"])["amount_chf"].sum()
              .unstack().reindex(columns=sorted(tx["date"].str[:7].unique())).fillna(0.0))
    cv = salary.std(axis=1, ddof=0) / salary.mean(axis=1).replace(0, np.nan)
    out = {}
    for source, people in profiles.groupby("source_dataset"):
        ids = people.index
        f = flows.reindex(ids).fillna(0.0)
        income, fixed, variable = f.get("income", 0.0), -f.get("fixed_costs", 0.0), -f.get("variable_spending", 0.0)
        one_off = f.get("one_off", 0.0)
        net = f.sum(axis=1)
        rows = tx[tx["profile_id"].isin(ids)]
        out[source] = {
            "profiles": int(len(ids)),
            "employment_mix": people["employment_status"].value_counts(normalize=True).round(3).to_dict(),
            "household_mix": people["household_type"].value_counts(normalize=True).round(3).to_dict(),
            "age_median": float(people["age_at_start"].median()),
            "transactions_per_person_month": round(len(rows) / len(ids) / schema.N_MONTHS, 1),
            "imputed_transaction_share": round(float(rows["imputed"].mean()), 3),
            "category_share_of_rows": rows["category"].value_counts(normalize=True).round(3).to_dict(),
            "median_monthly_chf": {
                "income": round(float(income.median()), 0),
                "fixed_costs": round(float(fixed.median()), 0),
                "variable_spending": round(float(variable.median()), 0),
                "one_off_net": round(float(one_off.median()), 0),
                "net_cash_flow": round(float(net.median()), 0),
            },
            "median_income_by_employment": (income.groupby(people["employment_status"]).median().round(0).to_dict()),
            "median_savings_rate": round(float((net / income.replace(0, np.nan)).median()), 3),
            "share_with_rent": round(float(rows.loc[rows["category"] == "housing_rent", "profile_id"].nunique() / len(ids)), 3),
            "share_negative_net_cash_flow": round(float((net < 0).mean()), 3),
            f"share_irregular_income_cv_over_{irregular_cv}": round(float((cv.reindex(ids) > irregular_cv).mean()), 3),
            "median_opening_cash_chf": round(float(people["opening_cash_chf"].median()), 0),
        }
    return out
