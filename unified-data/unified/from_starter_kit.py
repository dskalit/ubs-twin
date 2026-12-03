"""Starter-kit synthetic data (Data/) -> common format. Nothing is imputed here."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from . import schema


def load(data_dir: Path) -> dict[str, pd.DataFrame]:
    profiles = pd.read_csv(data_dir / "synthetic-profiles.csv")
    profiles["source_dataset"] = schema.SOURCE_STARTER_KIT
    profiles["imputed_columns"] = ""
    profiles["imputation_donor"] = ""

    transactions = pd.read_csv(data_dir / "synthetic-transactions.csv",
                               usecols=["transaction_id", "profile_id", "date", "category", "amount_chf"])
    goals = pd.read_csv(data_dir / "synthetic-goals.csv")
    assets = pd.read_csv(data_dir / "synthetic-assets.csv")
    liabilities = pd.read_csv(data_dir / "synthetic-liabilities.csv")
    for table in (transactions, goals, assets, liabilities):
        table["imputed"] = False

    tables = {"profiles": profiles, "transactions": transactions, "goals": goals,
              "assets": assets, "liabilities": liabilities}
    return {name: frame[schema.columns(name)].copy() for name, frame in tables.items()}
