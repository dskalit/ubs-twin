"""Load the provided synthetic ledger and cut it into per-person history windows.

Step 1 of the plan was a rule-based generator for 200-500 fictional personas. The
repository already ships 1,200 synthetic profiles with 24 months of transactions each,
so this loader replaces the generator: nothing new is invented and nothing is real.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split

from . import config
from .tokenizer import EventTokenizer

_EPOCH = pd.Timestamp("1970-01-01")


def load_profiles(data_dir=config.DATA_DIR) -> pd.DataFrame:
    return pd.read_csv(data_dir / "synthetic-profiles.csv").set_index("profile_id")


def load_ledger(data_dir=config.DATA_DIR) -> pd.DataFrame:
    ledger = pd.read_csv(
        data_dir / "synthetic-transactions.csv",
        usecols=["transaction_id", "profile_id", "date", "category", "amount_chf"],
        parse_dates=["date"],
    )
    return ledger.sort_values(["profile_id", "date", "transaction_id"], kind="stable").reset_index(drop=True)


def split_profiles(profiles: pd.DataFrame, fractions=config.SPLIT_FRACTIONS, seed: int = config.SEED,
                   force_test=(config.DEMO_PROFILE_ID,)) -> dict[str, list[str]]:
    """Train / validation / test by profile, stratified by employment status.

    Profiles in force_test (Alexia) always land in test, so whatever the twin shows for
    them comes from models that never saw their data.
    """
    pool = [p for p in profiles.index if p not in force_test]
    strata = profiles.loc[pool, "employment_status"]
    train, rest = train_test_split(pool, train_size=fractions[0], stratify=strata, random_state=seed)
    val_share = fractions[1] / (fractions[1] + fractions[2])
    val, test = train_test_split(rest, train_size=val_share, stratify=strata.loc[rest], random_state=seed)
    test = list(test) + [p for p in force_test if p in profiles.index]
    return {"train": sorted(train), "val": sorted(val), "test": sorted(test)}


def profile_sources(profiles: pd.DataFrame) -> pd.Series:
    """Which dataset each profile comes from (the starter kit when the column is absent)."""
    if "source_dataset" in profiles:
        return profiles["source_dataset"]
    return pd.Series(config.PRIMARY_SOURCE, index=profiles.index, name="source_dataset")


def split_by_source(profiles: pd.DataFrame) -> dict[str, list[str]]:
    """split_profiles applied to each source on its own, then merged.

    A source's split depends only on its own profiles, so the starter-kit people get
    exactly the split they had when the encoder was trained on the starter kit alone, and
    the two encoders can be compared on the same test profiles."""
    sources = profile_sources(profiles)
    parts = [split_profiles(profiles[sources == s]) for s in sorted(sources.unique())]
    return {name: sorted(p for part in parts for p in part[name]) for name in ("train", "val", "test")}


def restrict(splits: dict[str, list[str]], keep) -> dict[str, list[str]]:
    keep = set(keep)
    return {name: [p for p in ids if p in keep] for name, ids in splits.items()}


class EventStore:
    """Each profile's events as date-sorted numpy arrays, so a window is two binary searches.

    Months are indexed from the first month in the ledger (2025-01 is month 0). A window
    (end_month, n_months) covers the n_months calendar months ending with end_month, and
    its as-of date is the last day of end_month.
    """

    def __init__(self, ledger: pd.DataFrame, tokenizer: EventTokenizer):
        self.tokenizer = tokenizer
        dates = ledger["date"]
        self.first_month = dates.min().to_period("M")
        self.n_months = (dates.max().to_period("M") - self.first_month).n + 1
        columns = {
            "day": (dates - _EPOCH).dt.days.to_numpy(np.int64),
            "month": ((dates.dt.year - self.first_month.year) * 12
                      + dates.dt.month - self.first_month.month).to_numpy(np.int64),
            "category": tokenizer.category_ids(ledger["category"]),
            "amount_id": tokenizer.amount_ids(ledger["amount_chf"]),
            "amount_chf": ledger["amount_chf"].to_numpy(float),
            "month_of_year": dates.dt.month.to_numpy(np.int64),
        }
        pids = ledger["profile_id"].to_numpy()
        if len(pids) > 1 and np.any(pids[1:] < pids[:-1]):
            raise ValueError("ledger must be sorted by profile_id, then date")
        starts = np.flatnonzero(np.r_[True, pids[1:] != pids[:-1]])
        ends = np.r_[starts[1:], len(pids)]
        self.profiles = {pids[s]: {k: v[s:e] for k, v in columns.items()} for s, e in zip(starts, ends)}
        month_ends = pd.period_range(self.first_month, periods=self.n_months, freq="M").to_timestamp(how="end")
        self.month_end_dates = month_ends.normalize()
        self.month_end_day = (self.month_end_dates - _EPOCH).days.to_numpy(np.int64)

    def month_index(self, month: str) -> int:
        return (pd.Period(month, "M") - self.first_month).n

    def month_end_date(self, index: int) -> str:
        return self.month_end_dates[index].date().isoformat()

    def window(self, pid: str, end_month: int, n_months: int) -> dict[str, np.ndarray]:
        start = end_month - n_months + 1
        if n_months < 1 or start < 0 or end_month >= self.n_months:
            raise ValueError(f"window ({end_month}, {n_months}) lies outside the ledger")
        events = self.profiles[pid]
        lo = np.searchsorted(events["month"], start, side="left")
        hi = np.searchsorted(events["month"], end_month, side="right")
        return {k: v[lo:hi] for k, v in events.items()}

    def tokens(self, pid: str, end_month: int, n_months: int) -> np.ndarray:
        """(events, 5) ids: category, amount bucket, recency bucket, calendar month, relative amount.

        The relative amount compares each event with the median of its category inside this
        window, so it uses nothing after the as-of date.
        """
        w = self.window(pid, end_month, n_months)
        recency = self.tokenizer.recency_ids(self.month_end_day[end_month] - w["day"])
        relative = self.tokenizer.relative_ids(w["amount_chf"], w["category"])
        return np.stack([w["category"], w["amount_id"], recency, w["month_of_year"], relative], axis=1)

    def monthly_sums(self, pid: str, end_month: int, n_months: int, counts: bool = False) -> np.ndarray:
        """(n_months, n_category) CHF summed per month and category id, oldest month first.

        With counts=True, the number of events instead of their CHF total.
        """
        w = self.window(pid, end_month, n_months)
        out = np.zeros((n_months, self.tokenizer.n_category))
        values = np.ones(len(w["category"])) if counts else w["amount_chf"]
        np.add.at(out, (w["month"] - (end_month - n_months + 1), w["category"]), values)
        return out
