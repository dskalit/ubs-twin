"""Fill what pragmatiq does not produce, by copying from a matched starter-kit person.

For each pragmatiq person, one donor is chosen among starter-kit profiles with the same
employment status and a household type that fits their marital status, close in age and
income (one of the 5 nearest, at random). Everything missing is copied from that one
donor, so the filled values stay consistent with each other the way they are in the
starter kit:

    canton, household type     copied
    opening cash, investments  copied, times the income ratio (bounded to 0.5-2)
    goals                      names, priorities and dates copied; targets times the income ratio
    personal loan              copied if the donor has one; principal times the income ratio
    health insurance           the donor's 24 monthly premiums (mandatory in Switzerland; pragmatiq
                               models UK users, who have none)

Copied values are flagged: `imputed_columns` + `imputation_donor` on profiles, `imputed` on rows.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import schema

# pragmatiq publishes married/single only; ours has four household types.
HOUSEHOLDS_FOR_MARITAL = {"married": ("couple", "family"), "single": ("single", "shared_housing")}
N_NEAREST = 5
AGE_SCALE_YEARS = 10.0          # 10 years of age weigh as much as one sd of log income
INCOME_RATIO_BOUNDS = (0.5, 2.0)
PROFILE_COLUMNS_IMPUTED = ("age_at_start", "canton", "household_type", "opening_cash_chf")


def choose_donors(recipients: pd.DataFrame, donors: pd.DataFrame, rng: np.random.Generator) -> pd.Series:
    """recipients: index profile_id; employment_status, marital, age_at_start, income.
    donors: index profile_id; employment_status, household_type, age_at_start, income.
    Returns the donor profile_id for each recipient."""
    log_income = np.log1p(donors["income"].clip(lower=0))
    income_scale = float(log_income.std()) or 1.0
    chosen = {}
    for pid, person in recipients.iterrows():
        pool = donors[donors["employment_status"] == person["employment_status"]]
        if pool.empty:
            raise ValueError(f"no starter-kit donor with employment status {person['employment_status']!r}")
        fitting = pool[pool["household_type"].isin(HOUSEHOLDS_FOR_MARITAL.get(person["marital"], ()))]
        pool = fitting if not fitting.empty else pool
        distance = (np.abs(np.log1p(max(person["income"], 0.0)) - log_income[pool.index]) / income_scale
                    + np.abs(person["age_at_start"] - pool["age_at_start"]) / AGE_SCALE_YEARS)
        nearest = distance.nsmallest(min(N_NEAREST, len(pool))).index.to_numpy()
        chosen[pid] = nearest[rng.integers(len(nearest))]
    return pd.Series(chosen, name="donor")


def income_ratio(recipient_income: pd.Series, donor_income: pd.Series) -> pd.Series:
    ratio = (recipient_income.clip(lower=0) + 1.0) / (donor_income.clip(lower=0).to_numpy() + 1.0)
    return ratio.clip(*INCOME_RATIO_BOUNDS)


def fill_from_donors(people: pd.DataFrame, donors: pd.Series, ratio: pd.Series, starter: dict[str, pd.DataFrame],
                     health_insurance: bool = True) -> dict[str, pd.DataFrame]:
    """Build the pragmatiq rows of every table except the observed transactions.

    people: index profile_id with employment_status, age_at_start. Returns profiles, goals,
    assets, liabilities and the imputed health-insurance transactions (without ids)."""
    sk_profiles = starter["profiles"].set_index("profile_id")
    donor_rows = sk_profiles.loc[donors.to_numpy()]
    profiles = pd.DataFrame({
        "profile_id": people.index,
        "source_dataset": schema.SOURCE_PRAGMATIQ,
        "age_at_start": people["age_at_start"].astype(int).to_numpy(),
        "canton": donor_rows["canton"].to_numpy(),
        "employment_status": people["employment_status"].to_numpy(),
        "household_type": donor_rows["household_type"].to_numpy(),
        "opening_cash_chf": (donor_rows["opening_cash_chf"].to_numpy() * ratio.to_numpy()).round(2),
        "as_of_date": schema.WINDOW_START,
        "imputed_columns": ";".join(PROFILE_COLUMNS_IMPUTED),
        "imputation_donor": donors.to_numpy(),
    })

    def copy_rows(table: str, id_prefix: str, scaled: tuple[str, ...]) -> pd.DataFrame:
        source = starter[table]
        parts = []
        for pid, donor in donors.items():
            rows = source[source["profile_id"] == donor].copy()
            if rows.empty:
                continue
            rows["profile_id"] = pid
            for column in scaled:
                rows[column] = (rows[column] * ratio[pid]).round(2)
            parts.append(rows)
        out = pd.concat(parts, ignore_index=True) if parts else source.iloc[:0].copy()
        out["imputed"] = True
        return _renumber(out, schema.TABLES[table]["key"], id_prefix)

    goals = copy_rows("goals", "G", ("target_amount_chf",))
    liabilities = copy_rows("liabilities", "L", ("opening_principal_chf",))
    investments = copy_rows("assets", "AS", ("value_chf",))
    investments = investments[investments["asset_type"] == "investment_portfolio"]
    cash = pd.DataFrame({"asset_id": [f"AS-{pid}-CASH" for pid in profiles["profile_id"]],
                         "profile_id": profiles["profile_id"], "asset_type": "cash",
                         "value_chf": profiles["opening_cash_chf"], "imputed": True})
    investments = investments.assign(asset_id=[f"AS-{pid}-INV" for pid in investments["profile_id"]])
    assets = pd.concat([cash, investments], ignore_index=True)

    premiums = pd.DataFrame(columns=["profile_id", "date", "category", "amount_chf", "imputed"])
    if health_insurance:
        sk_tx = starter["transactions"]
        sk_premiums = sk_tx[sk_tx["category"] == "health_insurance"]
        by_donor = {d: rows for d, rows in sk_premiums.groupby("profile_id")}
        parts = [by_donor[d].assign(profile_id=pid) for pid, d in donors.items() if d in by_donor]
        if parts:
            premiums = pd.concat(parts, ignore_index=True)[["profile_id", "date", "category", "amount_chf"]]
            premiums["imputed"] = True

    return {"profiles": profiles,
            "goals": goals[schema.columns("goals")],
            "assets": assets[schema.columns("assets")],
            "liabilities": liabilities[schema.columns("liabilities")],
            "premiums": premiums}


def _renumber(rows: pd.DataFrame, key: str, prefix: str) -> pd.DataFrame:
    """G-PQ00012-01, G-PQ00012-02, ... in the starter kit's style."""
    rows = rows.copy()
    sequence = rows.groupby("profile_id").cumcount() + 1
    rows[key] = [f"{prefix}-{pid}-{n:02d}" for pid, n in zip(rows["profile_id"], sequence)]
    return rows


def assign_transaction_ids(tx: pd.DataFrame) -> pd.Series:
    """T-PQ00012-202503-0004: per person and month, in date order (starter-kit style)."""
    month = pd.to_datetime(tx["date"]).dt.strftime("%Y%m")
    sequence = tx.groupby([tx["profile_id"], month]).cumcount() + 1
    return pd.Series([f"T-{pid}-{m}-{n:04d}" for pid, m, n in zip(tx["profile_id"], month, sequence)],
                     index=tx.index)
