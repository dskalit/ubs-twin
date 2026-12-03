"""Dataset and upload readers, validation rules (plan 01 §2, §3.1).

No function here reads the system clock: the reference date ``as_of_date`` is explicit (dataset mode:
the latest transaction date of the whole ledger file; upload mode: an input or the latest date of the
upload).
"""

from __future__ import annotations

import functools
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from fintwin.profile.categorise import normalise_category
from fintwin.profile.errors import ProfileInputError
from fintwin.profile.models import Warning_
from fintwin.profile.questionnaire import validate_answers
from fintwin.reference import catalog

__all__ = ["ProfileInputError", "ProfileInputs", "CleanLedger", "DatasetRecord", "clean_transactions",
           "load_dataset", "list_profile_ids", "dataset_as_of_date"]

REQUIRED_COLUMNS = ("date", "amount_chf", "category")
DATA_FILES = {
    "profiles": "synthetic-profiles.csv", "transactions": "synthetic-transactions.csv",
    "cash": "synthetic-cash-balances.csv", "accounts": "synthetic-accounts.csv",
    "assets": "synthetic-assets.csv", "liabilities": "synthetic-liabilities.csv",
    "goals": "synthetic-goals.csv",
}


# --------------------------------------------------------------------------------------------
# cleaning (plan 01 §3.1)
# --------------------------------------------------------------------------------------------

@dataclass
class CleanLedger:
    """A validated ledger: ``frame`` has ``date`` (Timestamp), ``month_idx``, ``day``, ``amount`` (CHF,
    signed), ``category`` (ledger category)."""

    frame: pd.DataFrame
    warnings: list[Warning_] = field(default_factory=list)
    as_of_date: str | None = None


def _as_iso_date(value: str, what: str) -> pd.Timestamp:
    ts = pd.to_datetime(value, format="%Y-%m-%d", errors="coerce")
    if pd.isna(ts):
        raise ProfileInputError(f"{what} must be a date YYYY-MM-DD, got {value!r}")
    return ts


def clean_transactions(raw: pd.DataFrame, as_of_date: str | None = None,
                       history_end_month: str | None = None) -> CleanLedger:
    """Apply the validation rules of plan 01 §3.1 to raw ledger rows.

    Required columns ``date`` (YYYY-MM-DD), ``amount_chf`` (signed), ``category``; optional
    ``transaction_id``, ``transaction_type``, ``currency``, ``description``. Rows after ``history_end_month``
    are dropped first and silently; ``as_of_date`` ``None`` means the latest date in ``raw``.
    """
    missing = [c for c in REQUIRED_COLUMNS if c not in raw.columns]
    if missing:
        raise ProfileInputError(f"transactions are missing the required column(s): {', '.join(missing)}")
    if "currency" in raw.columns:
        currencies = {str(c).strip().upper() for c in raw["currency"].dropna() if str(c).strip()}
        if currencies - {"CHF"}:
            raise ProfileInputError("only CHF transactions are supported; found currency "
                                    + ", ".join(sorted(currencies - {"CHF"})))
    warnings: list[Warning_] = []
    date = pd.to_datetime(raw["date"].astype("string"), format="%Y-%m-%d", errors="coerce")
    amount = pd.to_numeric(raw["amount_chf"], errors="coerce").astype(float)
    valid = date.notna() & amount.notna() & np.isfinite(amount) & (amount != 0)
    if history_end_month is not None:
        limit = pd.Timestamp(f"{history_end_month}-01") + pd.offsets.MonthEnd(0)
        valid_or_bad = ~(date.notna() & (date > limit))
        raw, date, amount, valid = raw[valid_or_bad], date[valid_or_bad], amount[valid_or_bad], valid[valid_or_bad]
    n_invalid = int((~valid).sum())
    if len(raw) > 0 and not valid.any():
        raise ProfileInputError(f"no valid transactions ({n_invalid} rows dropped: unparseable date or amount, "
                                "or amount 0)")
    if n_invalid:
        warnings.append(Warning_(code="ROWS_DROPPED_INVALID", message=(
            f"{n_invalid} row(s) dropped: unparseable date or amount, or amount 0")))
    frame = pd.DataFrame({"date": date[valid], "amount": amount[valid],
                          "category": normalise_category(raw.loc[valid.to_numpy(), "category"])})
    for column in ("transaction_id", "transaction_type"):
        if column in raw.columns:
            frame[column] = raw.loc[valid.to_numpy(), column].astype("string")
    if "transaction_id" in frame.columns:
        ids = frame["transaction_id"]
        duplicated = ids.notna() & (ids != "") & ids.duplicated(keep="first")
        if duplicated.any():
            warnings.append(Warning_(code="DUPLICATE_TRANSACTIONS", message=(
                f"{int(duplicated.sum())} row(s) dropped: duplicate transaction_id (first kept)")))
            frame = frame[~duplicated.to_numpy()]
    if as_of_date is None and not frame.empty:
        as_of_date = frame["date"].max().strftime("%Y-%m-%d")
    if as_of_date is not None and not frame.empty:
        future = frame["date"] > _as_iso_date(as_of_date, "as_of_date")
        if future.any():
            warnings.append(Warning_(code="FUTURE_TRANSACTIONS", message=(
                f"{int(future.sum())} row(s) dropped: dated after the reference date {as_of_date}")))
            frame = frame[~future.to_numpy()]
    if "transaction_type" in frame.columns:
        kind = frame["transaction_type"].str.lower()
        bad = ((kind == "income") & (frame["amount"] < 0)) | ((kind == "expense") & (frame["amount"] > 0))
        if bad.any():
            warnings.append(Warning_(code="SIGN_MISMATCH", message=(
                f"{int(bad.sum())} row(s) have a sign that contradicts transaction_type; the sign of "
                "the amount is used")))
    frame = frame.assign(month_idx=frame["date"].dt.year * 12 + frame["date"].dt.month - 1,
                         day=frame["date"].dt.day).reset_index(drop=True)
    return CleanLedger(frame=frame, warnings=warnings, as_of_date=as_of_date)


# --------------------------------------------------------------------------------------------
# dataset mode (plan 01 §2.1)
# --------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class DatasetRecord:
    """Everything the files of ``Data/`` say about one synthetic profile."""

    profile: dict[str, Any]
    cash_by_month: dict[str, float]  # closing cash of the cash account(s), per month
    opening_cash_chf: float
    investments_chf: float
    liabilities: tuple[dict[str, Any], ...]
    goals: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class Dataset:
    """The whole synthetic dataset, read once (read-only)."""

    as_of_date: str
    transactions: dict[str, pd.DataFrame]
    records: dict[str, DatasetRecord]


def data_dir(path: str | Path | None = None) -> Path:
    """``Data/`` of the repository (or ``path``)."""
    return Path(path) if path is not None else catalog.repo_root() / "Data"


def _read(folder: Path, key: str, **kwargs: Any) -> pd.DataFrame:
    return pd.read_csv(folder / DATA_FILES[key], keep_default_na=False, **kwargs)


@functools.lru_cache(maxsize=4)
def _load(folder: str) -> Dataset:
    root = Path(folder)
    profiles = _read(root, "profiles", dtype=str)
    tx = _read(root, "transactions", dtype={"transaction_id": str, "profile_id": str, "date": str,
                                            "transaction_type": str, "category": str, "currency": str},
               usecols=["transaction_id", "profile_id", "date", "transaction_type", "category",
                        "amount_chf", "currency"])
    cash = _read(root, "cash", dtype={"profile_id": str, "month": str})
    accounts = _read(root, "accounts", dtype={"profile_id": str})
    assets = _read(root, "assets", dtype={"profile_id": str})
    liabilities = _read(root, "liabilities", dtype={"profile_id": str})
    goals = _read(root, "goals", dtype={"profile_id": str, "target_date": str})
    as_of_date = str(tx["date"].max())
    frames = {pid: frame.drop(columns="profile_id").reset_index(drop=True)
              for pid, frame in tx.groupby("profile_id", sort=True)}
    cash_by = {pid: dict(zip(g["month"], g["closing_cash_chf"].astype(float), strict=True))
               for pid, g in cash.groupby("profile_id")}
    opening = accounts[accounts["account_type"] == "cash"].groupby("profile_id")["opening_balance_chf"].sum()
    invest = assets[assets["asset_type"] != "cash"].groupby("profile_id")["value_chf"].sum()
    records: dict[str, DatasetRecord] = {}
    liab_by = {pid: g.to_dict("records") for pid, g in liabilities.groupby("profile_id")}
    goal_by = {pid: g.to_dict("records") for pid, g in goals.groupby("profile_id")}
    for rec in profiles.to_dict("records"):
        pid = rec["profile_id"]
        records[pid] = DatasetRecord(
            profile=rec, cash_by_month=cash_by.get(pid, {}),
            opening_cash_chf=float(opening.get(pid, rec["opening_cash_chf"])),
            investments_chf=float(invest.get(pid, 0.0)),
            liabilities=tuple(liab_by.get(pid, [])), goals=tuple(goal_by.get(pid, [])))
    return Dataset(as_of_date=as_of_date, transactions=frames, records=records)


def load_dataset(path: str | Path | None = None) -> Dataset:
    """Read ``Data/`` once (cached per folder)."""
    return _load(str(data_dir(path).resolve()))


def list_profile_ids(path: str | Path | None = None) -> list[str]:
    """Sorted ids of the synthetic profiles."""
    return sorted(load_dataset(path).records)


def dataset_as_of_date(path: str | Path | None = None) -> str:
    """Latest transaction date of the whole ledger file, the same for every profile (plan 01 §2.1)."""
    return load_dataset(path).as_of_date


# --------------------------------------------------------------------------------------------
# inputs
# --------------------------------------------------------------------------------------------

@dataclass
class ProfileInputs:
    """Everything ``build_profile`` needs about one person.

    Build with :meth:`from_dataset` or :meth:`from_upload`. ``transactions`` has the upload columns
    (``date``, ``amount_chf``, ``category``, optional ``transaction_id``, ``transaction_type``,
    ``currency``); ``answers`` maps question ids to validated values.
    """

    profile_id: str
    source: str
    display_name: str | None
    transactions: pd.DataFrame
    answers: dict[str, Any] = field(default_factory=dict)
    as_of_date: str | None = None
    dataset: DatasetRecord | None = None

    @classmethod
    def from_dataset(cls, profile_id: str, answers: dict[str, Any] | None = None,
                     data_path: str | Path | None = None) -> ProfileInputs:
        """Inputs of a synthetic profile of ``Data/``; ``answers`` are optional overrides."""
        data = load_dataset(data_path)
        if profile_id not in data.records:
            raise ProfileInputError(f"unknown profile id {profile_id!r}")
        record = data.records[profile_id]
        frame = data.transactions.get(profile_id)
        if frame is None:
            frame = pd.DataFrame(columns=["transaction_id", "date", "transaction_type", "category",
                                          "amount_chf", "currency"])
        return cls(profile_id=profile_id, source="dataset", display_name=record.profile.get("display_name") or None,
                   transactions=frame, answers=validate_answers(answers or {}),
                   as_of_date=data.as_of_date, dataset=record)

    @classmethod
    def from_upload(cls, transactions: pd.DataFrame | list[dict[str, Any]] | str | Path,
                    answers: dict[str, Any] | None = None, as_of_date: str | None = None,
                    display_name: str | None = None) -> ProfileInputs:
        """Inputs of an uploaded ledger (DataFrame, list of row dicts, or a ``.csv`` / ``.json`` path).

        ``answers`` is the answers document of ``questionnaire-answers.schema.json`` or just its
        ``answers`` mapping. ``money.cash_today_chf`` is required. The profile id is a hash of the content
        (no clock, no randomness).
        """
        frame = _read_upload(transactions)
        clean = validate_answers(answers or {}, upload=True)
        if as_of_date is not None:
            _as_iso_date(as_of_date, "as_of_date")
        return cls(profile_id=_upload_id(frame, clean, as_of_date), source="upload", display_name=display_name,
                   transactions=frame, answers=clean, as_of_date=as_of_date, dataset=None)


def _read_upload(source: pd.DataFrame | list[dict[str, Any]] | str | Path) -> pd.DataFrame:
    if isinstance(source, pd.DataFrame):
        return source.copy()
    if isinstance(source, (str, Path)):
        path = Path(source)
        if path.suffix.lower() == ".json":
            with path.open(encoding="utf-8") as fh:
                return pd.DataFrame(json.load(fh))
        return pd.read_csv(path, dtype=str, keep_default_na=False)
    rows = list(source)
    return pd.DataFrame(rows) if rows else pd.DataFrame(columns=list(REQUIRED_COLUMNS))


def _upload_id(frame: pd.DataFrame, answers: dict[str, Any], as_of_date: str | None) -> str:
    rows = sorted(
        "|".join(str(row.get(c, "")) for c in ("date", "amount_chf", "category", "transaction_id", "description"))
        for row in frame.to_dict("records"))
    payload = json.dumps({"rows": rows, "answers": answers, "as_of_date": as_of_date}, sort_keys=True, default=str)
    return "U-" + hashlib.sha256(payload.encode()).hexdigest()[:8]
