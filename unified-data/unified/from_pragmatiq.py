"""pragmatiq generator output (raw/pragmatiq/*.parquet) -> common format.

What is taken from pragmatiq: card payments, salary, pension, invoices, student finance,
rent and subscriptions (as dated, signed amounts mapped to our categories), plus age band,
occupation and marital status. Everything else pragmatiq writes (app sessions, trading,
marketing messages, the transfer graph, the label tables) has no counterpart in the twin
and is not read.

Amounts: pragmatiq keeps its world in GBP and writes each amount unsigned in the
transaction currency. Here they are converted back to GBP with pragmatiq's own fixed
rates, signed from the transaction type, and later scaled to CHF by `chf_per_gbp`.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from . import schema

# pragmatiq/data/synthetic/config.py FX_PER_GBP (fixed mid-2023 rates, held flat).
FX_PER_GBP = {"GBP": 1.0, "EUR": 1.17, "PLN": 5.05, "USD": 1.27}

# Card and direct-debit spending: merchant category code -> our category.
MCC_TO_CATEGORY = {
    "5411": "groceries",      # grocery stores (also HelloFresh boxes)
    "5812": "restaurants",    # restaurants
    "5814": "restaurants",    # fast food
    "4111": "transport",      # local transport
    "4121": "transport",      # taxis / rideshare
    "5541": "transport",      # fuel
    "4511": "travel",         # airlines
    "7011": "travel",         # hotels
    "5969": "retail",         # online marketplaces (also Amazon Prime)
    "5732": "retail",         # electronics
    "5651": "retail",         # clothing
    "5944": "retail",         # jewellery
    "5942": "retail",         # books (also news subscriptions)
    "6011": "retail",         # ATM cash: spent on unknown things, counted as variable spending
    "5912": "pharmacy",       # pharmacies
    "8011": "pharmacy",       # medical services
    "4814": "telecom",
    "4900": "utilities",
    "5815": "leisure",        # streaming and digital media
    "5816": "leisure",        # digital games
    "7995": "leisure",        # betting / casino
    "7997": "leisure",        # gyms / clubs
}
# Bank transfers carry the no-MCC code 0000; the payer or payee name says what they are.
TRANSFER_CODE = "0000"
TRANSFER_MERCHANT_TO_CATEGORY = {
    "EMPLOYER PAYROLL": "salary_or_support",
    "STATE PENSION": "salary_or_support",
    "CLIENT INVOICE": "salary_or_support",
    "STUDENT FINANCE": "salary_or_support",
    "LANDLORD STANDING ORDER": "housing_rent",
}
INFLOW_TYPES = {"credit_transfer"}
OUTFLOW_TYPES = {"card_payment", "atm_withdrawal", "direct_debit", "standing_order"}
# Transaction types left out, with the reason (counts and amounts go to the build report).
DROPPED_TYPES = {
    "p2p_in": "money from other users: no counterpart in the starter-kit ledger",
    "p2p_out": "money to other users: no counterpart in the starter-kit ledger",
    "crypto_topup": "moves money into an investment pot, not spending",
    "overdraft_fee": "follows pragmatiq's own balance, which is replaced by the imputed opening cash",
}
CARD_TYPES = ("card_payment", "atm_withdrawal")

OCCUPATION_TO_EMPLOYMENT = {
    "employee": "employed",
    "executive": "employed",
    "self_employed": "self_employed",
    "retired": "retired",
    "student": "student",
}

# Who is kept. A pragmatiq account can be a person's secondary card (spending drops to 4 %
# of normal in "dormant" months) or be closed part-way (churn); either would read as a
# collapse in spending or income that never happened. Keep people whose account is their
# everyday account for the whole window.
OPENED_BEFORE = "2024-12-01"   # at least a month of history before the window starts
LOW_MONTH_SHARE = 0.25         # a month with card payments below 25 % of the person's median is "low"


def read_transactions(raw_dir: Path) -> pd.DataFrame:
    """Transaction events with the fields we need, one column each."""
    table = pq.read_table(raw_dir / "events.parquet", columns=["user_id", "ts", "source", "fields"],
                          filters=[("source", "=", "transaction")])
    fields = table.column("fields")
    columns = {"user_id": table.column("user_id"), "ts": table.column("ts")}
    for key in ("amount", "currency", "mcc", "merchant", "txn_type"):
        columns[key] = pc.map_lookup(fields, pa.scalar(key, pa.string()), "first")
    frame = pa.table(columns).to_pandas()
    frame["amount"] = frame["amount"].astype(float)
    return frame


def read_profiles(raw_dir: Path) -> pd.DataFrame:
    table = pq.read_table(raw_dir / "profiles.parquet")
    frame = pd.DataFrame({"user_id": table.column("user_id").to_pylist()})
    attributes = table.column("attributes")
    for key in ("age_band", "occupation", "marital"):
        frame[key] = pc.map_lookup(attributes, pa.scalar(key, pa.string()), "first").to_pylist()
    frame["account_opened"] = [
        next((m["ts"] for m in milestones if m["key"] == "account_opened"), None)
        for milestones in table.column("lifelong").to_pylist()
    ]
    frame["account_opened"] = pd.to_datetime(frame["account_opened"])
    return frame


def profile_id(user_id: str) -> str:
    """u_00000123 -> PQ00123 (P00123 is the starter kit's scheme)."""
    return f"PQ{int(user_id.rsplit('_', 1)[1]):05d}"


def categorise(tx: pd.DataFrame) -> pd.DataFrame:
    """Add `category` and signed `amount_gbp`; drop the types in DROPPED_TYPES.

    Any transaction type, merchant code or transfer name not listed above raises, so a
    change in the generator cannot slip through as silently mislabelled rows.
    """
    known = INFLOW_TYPES | OUTFLOW_TYPES | set(DROPPED_TYPES)
    unknown_types = sorted(set(tx["txn_type"]) - known)
    if unknown_types:
        raise ValueError(f"unmapped pragmatiq transaction types: {unknown_types}")
    tx = tx[~tx["txn_type"].isin(DROPPED_TYPES)].copy()

    transfer = tx["mcc"] == TRANSFER_CODE
    tx["category"] = np.where(transfer, tx["merchant"].map(TRANSFER_MERCHANT_TO_CATEGORY),
                              tx["mcc"].map(MCC_TO_CATEGORY))
    missing = tx["category"].isna()
    if missing.any():
        examples = tx.loc[missing, ["txn_type", "mcc", "merchant"]].drop_duplicates().head(10)
        raise ValueError(f"unmapped pragmatiq transactions:\n{examples.to_string(index=False)}")

    unknown_ccy = sorted(set(tx["currency"]) - set(FX_PER_GBP))
    if unknown_ccy:
        raise ValueError(f"no exchange rate for {unknown_ccy}")
    sign = np.where(tx["txn_type"].isin(INFLOW_TYPES), 1.0, -1.0)
    tx["amount_gbp"] = sign * tx["amount"] / tx["currency"].map(FX_PER_GBP)
    return tx


def everyday_users(tx: pd.DataFrame, profiles: pd.DataFrame) -> pd.Index:
    """Users whose account carries their whole financial life through the window.

    Kept: account opened before OPENED_BEFORE; income in the first and in the last quarter
    (student finance arrives once a term); card spending in the last month; and never two
    months in a row with card spending below LOW_MONTH_SHARE of the person's median month.
    """
    months = pd.period_range(schema.WINDOW_START, schema.WINDOW_END, freq="M")
    window = tx[(tx["ts"] >= schema.WINDOW_START) & (tx["ts"] < pd.Timestamp(schema.WINDOW_END) + pd.Timedelta(days=1))]
    users = profiles.loc[profiles["account_opened"] < OPENED_BEFORE, "user_id"]

    def per_month(rows: pd.DataFrame) -> pd.DataFrame:
        counts = rows.groupby(["user_id", rows["ts"].dt.to_period("M")]).size().unstack()
        return counts.reindex(index=users, columns=months).fillna(0)

    income = per_month(window[window["txn_type"].isin(INFLOW_TYPES)])
    card = per_month(window[window["txn_type"].isin(CARD_TYPES)])
    alive = (income.iloc[:, :3].sum(axis=1) > 0) & (income.iloc[:, -3:].sum(axis=1) > 0) & (card.iloc[:, -1] > 0)
    low = card.lt(LOW_MONTH_SHARE * card.median(axis=1), axis=0)
    low_spell = (low & low.shift(-1, axis=1, fill_value=False)).any(axis=1)
    return pd.Index(users[(alive & ~low_spell).to_numpy()])


def load(raw_dir: Path, rng: np.random.Generator, max_users: int | None = None) -> dict:
    """Read, filter and categorise. Amounts stay in GBP (`amount_gbp`) until scaled."""
    raw_dir = Path(raw_dir)
    raw_tx = read_transactions(raw_dir)
    raw_profiles = read_profiles(raw_dir)
    keep = everyday_users(raw_tx, raw_profiles)
    if max_users is not None and len(keep) > max_users:
        keep = pd.Index(sorted(rng.choice(keep.to_numpy(), size=max_users, replace=False)))

    in_window = (raw_tx["ts"] >= schema.WINDOW_START) & (raw_tx["ts"] < pd.Timestamp(schema.WINDOW_END) + pd.Timedelta(days=1))
    window_tx = raw_tx[in_window & raw_tx["user_id"].isin(keep)]
    dropped = (window_tx[window_tx["txn_type"].isin(DROPPED_TYPES)]
               .assign(amount_gbp=lambda d: d["amount"] / d["currency"].map(FX_PER_GBP))
               .groupby("txn_type")["amount_gbp"].agg(["count", "sum"]))
    tx = categorise(window_tx)
    tx["profile_id"] = tx["user_id"].map(profile_id)
    tx["date"] = tx["ts"].dt.normalize()
    tx = tx.sort_values(["profile_id", "ts"], kind="stable")[["profile_id", "date", "category", "amount_gbp"]]

    people = raw_profiles[raw_profiles["user_id"].isin(keep)].copy()
    unknown_occupations = sorted(set(people["occupation"]) - set(OCCUPATION_TO_EMPLOYMENT))
    if unknown_occupations:
        raise ValueError(f"unmapped pragmatiq occupations: {unknown_occupations}")
    people["profile_id"] = people["user_id"].map(profile_id)
    people["employment_status"] = people["occupation"].map(OCCUPATION_TO_EMPLOYMENT)
    # Only the decade is published (e.g. "30-39"); draw the year within it.
    low = people["age_band"].str.split("-").str[0].astype(int)
    people["age_at_start"] = low + rng.integers(0, 10, size=len(people))
    people = people.set_index("profile_id")[["employment_status", "marital", "age_at_start", "account_opened"]]

    report = {
        "generated_users": int(len(raw_profiles)),
        "kept_users": int(len(people)),
        "kept_share": round(len(keep) / max(len(raw_profiles), 1), 3),
        "dropped_transactions": {k: {"rows": int(v["count"]), "gbp": round(float(v["sum"]), 2)}
                                 for k, v in dropped.iterrows()},
    }
    return {"profiles": people.sort_index(), "transactions": tx.reset_index(drop=True), "report": report}


def monthly_income(transactions: pd.DataFrame, amount_column: str, year: int = 2025) -> pd.Series:
    """Mean monthly salary_or_support in `year`, per profile (12-month average)."""
    rows = transactions[(transactions["category"] == "salary_or_support")
                        & (pd.to_datetime(transactions["date"]).dt.year == year)]
    return rows.groupby("profile_id")[amount_column].sum() / 12.0


def chf_per_gbp(starter_tx: pd.DataFrame, starter_profiles: pd.DataFrame,
                pq_tx: pd.DataFrame, pq_profiles: pd.DataFrame) -> float:
    """One price-level factor: median employed income in the starter kit (CHF) over median
    employed income in pragmatiq (GBP). Every pragmatiq amount is multiplied by it, which
    keeps each person's budget shares as pragmatiq made them while putting incomes on the
    starter kit's scale. It is a calibration, not an exchange rate (spot is about 1.1)."""
    employed_sk = starter_profiles.loc[starter_profiles["employment_status"] == "employed", "profile_id"]
    employed_pq = pq_profiles.index[pq_profiles["employment_status"] == "employed"]
    sk = monthly_income(starter_tx, "amount_chf").reindex(employed_sk).median()
    pq_income = monthly_income(pq_tx, "amount_gbp").reindex(employed_pq).median()
    return float(sk / pq_income)
