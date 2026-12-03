"""Category map (plan 01 §3.2): ledger category -> model category, class, model, direction."""

from __future__ import annotations

import functools
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from fintwin.profile.models import Warning_

CONFIG_DIR = Path(__file__).resolve().parents[3] / "config"
OTHER_EXPENSE = "other_expense"
OTHER_INCOME = "other_income"
UNCATEGORISED = "uncategorised"


@dataclass(frozen=True)
class CategorySpec:
    """One model category (a row of ``category_map.csv`` or a dynamic ``other_*`` category)."""

    model_category: str
    label: str
    ledger_categories: tuple[str, ...]
    class_: str
    model: str
    direction: str
    flexible: bool
    reference_table: str | None

    @property
    def sign(self) -> int:
        """+1 for inflows, -1 for outflows (plan 00 §4: amounts are stored positive)."""
        return 1 if self.direction == "in" else -1


def normalise_category(series: pd.Series) -> pd.Series:
    """Ledger category names before the map lookup: lower case, trimmed, runs of spaces and ``-`` -> ``_``
    (plan 01 §3.2), so ``Groceries`` and ``housing rent`` match ``groceries`` and ``housing_rent``.
    Blank names become ``uncategorised``."""
    clean = (series.astype("string").str.strip().str.lower().str.replace(r"[\s\-]+", "_", regex=True)
             .fillna("").replace("", UNCATEGORISED))
    return clean.astype(str)


@functools.lru_cache(maxsize=1)
def _labels() -> dict[str, str]:
    with (CONFIG_DIR / "category_labels.json").open(encoding="utf-8") as fh:
        return {k: v for k, v in json.load(fh).items() if not k.startswith("_")}


@functools.lru_cache(maxsize=1)
def category_map() -> tuple[CategorySpec, ...]:
    """The categories of ``modelling/config/category_map.csv`` in file order."""
    df = pd.read_csv(CONFIG_DIR / "category_map.csv", dtype=str, keep_default_na=False)
    labels = _labels()
    specs: dict[str, dict] = {}
    for rec in df.to_dict("records"):
        spec = specs.setdefault(rec["model_category"], {"ledger": [], "rec": rec})
        spec["ledger"].append(rec["ledger_category"])
    return tuple(
        CategorySpec(
            model_category=name, label=labels.get(name, name), ledger_categories=tuple(sorted(v["ledger"])),
            class_=v["rec"]["class"], model=v["rec"]["model"], direction=v["rec"]["direction"],
            flexible=v["rec"]["flexible"] == "true", reference_table=v["rec"]["reference_table"] or None,
        )
        for name, v in specs.items()
    )


@functools.lru_cache(maxsize=1)
def ledger_index() -> dict[str, str]:
    """``ledger_category -> model_category`` for the known categories."""
    df = pd.read_csv(CONFIG_DIR / "category_map.csv", dtype=str, keep_default_na=False)
    return dict(zip(df["ledger_category"], df["model_category"], strict=True))


def known_model_categories() -> tuple[str, ...]:
    """Model categories of the map plus the dynamic ``other_*`` ones (valid ``planned_changes`` targets)."""
    return (*(s.model_category for s in category_map()), OTHER_EXPENSE, OTHER_INCOME)


def assign_model_categories(df: pd.DataFrame) -> tuple[pd.DataFrame, list[Warning_], dict[str, list[str]]]:
    """Add ``model_category`` to a cleaned ledger.

    Unknown ledger categories become ``other_expense`` (amount < 0) or ``other_income`` (amount > 0), with a
    warning ``UNKNOWN_CATEGORY`` per unknown name. Returns the frame, the warnings and the unknown ledger
    names per ``other_*`` category (sorted).
    """
    index = ledger_index()
    mapped = df["category"].map(index)
    unknown = mapped.isna()
    fallback = np.where(df["amount"] < 0, OTHER_EXPENSE, OTHER_INCOME)
    out = df.copy()
    out["model_category"] = np.where(unknown, fallback, mapped.fillna(""))
    warnings: list[Warning_] = []
    names: dict[str, set[str]] = {OTHER_EXPENSE: set(), OTHER_INCOME: set()}
    if unknown.any():
        for (ledger, target), _ in out[unknown].groupby(["category", "model_category"], sort=True):
            names[target].add(ledger)
            warnings.append(Warning_(
                code="UNKNOWN_CATEGORY", category=target,
                message=f"ledger category {ledger!r} is not in the category map; modelled as {target}"))
    return out, warnings, {k: sorted(v) for k, v in names.items() if v}


def other_spec(name: str, ledger_categories: list[str], is_stream: bool) -> CategorySpec:
    """Spec of a dynamic ``other_expense`` / ``other_income`` category (plan 01 §3.2)."""
    outflow = name == OTHER_EXPENSE
    return CategorySpec(
        model_category=name, label=_labels().get(name, name), ledger_categories=tuple(ledger_categories),
        class_="habit_cost" if outflow else "income", model="stream" if is_stream else "event",
        direction="out" if outflow else "in", flexible=False, reference_table=None)
