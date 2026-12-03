"""Event tokenizer (plan section 3.1): each ledger row becomes five small integers.

    category  what the event was (housing_rent, groceries, salary_or_support, ...)
    amount    a log-scaled magnitude class instead of the raw CHF value
    recency   floor(log2(1 + days before the as-of date)): yesterday and a week ago
              stay apart, a year ago and fourteen months ago share a bucket
    month     calendar month. Not in the plan; added because this ledger is seasonal:
              bonuses land in December, travel in February and August, tuition in
              February and September.
    relative  the amount against the median of its category in the same window. Not in
              the plan; added because the amount bins are too coarse to show how much a
              person's salary moves from month to month (see README).

The sign of an amount is not encoded: every category in this ledger is always income
or always an expense, so the category already carries it.
"""
from __future__ import annotations

import numpy as np

from . import config

PAD, MASK, UNK = 0, 1, 2  # reserved ids; amount and relative use PAD and MASK, recency and month PAD


class EventTokenizer:
    n_month = 13  # PAD + 12 calendar months

    def __init__(self, categories, amount_edges=config.AMOUNT_EDGES_CHF,
                 recency_max_bucket=config.RECENCY_MAX_BUCKET, relative_edges=config.RELATIVE_EDGES):
        self.categories = sorted(set(categories))
        self.relative_edges = np.asarray(relative_edges, dtype=float)
        self.amount_edges = np.asarray(amount_edges, dtype=float)
        if np.any(np.diff(self.amount_edges) <= 0):
            raise ValueError("amount edges must be strictly increasing")
        self.recency_max_bucket = int(recency_max_bucket)
        self._ids = {c: i + 3 for i, c in enumerate(self.categories)}

    @classmethod
    def fit(cls, categories) -> "EventTokenizer":
        return cls(set(categories))

    @property
    def n_category(self) -> int:
        return len(self.categories) + 3  # + PAD, MASK, UNK

    @property
    def n_amount(self) -> int:
        return len(self.amount_edges) + 1 + 2  # buckets + PAD, MASK

    @property
    def n_relative(self) -> int:
        return len(self.relative_edges) + 1 + 2  # buckets + PAD, MASK

    @property
    def n_recency(self) -> int:
        return self.recency_max_bucket + 1 + 1  # buckets + PAD

    def category_id(self, category: str) -> int:
        return self._ids.get(category, UNK)

    def category_ids(self, categories) -> np.ndarray:
        return np.fromiter((self._ids.get(c, UNK) for c in categories), dtype=np.int64, count=len(categories))

    def amount_ids(self, amounts_chf) -> np.ndarray:
        """Bucket b covers [edge[b-1], edge[b]) CHF; bucket 0 is below the first edge."""
        bucket = np.searchsorted(self.amount_edges, np.abs(np.asarray(amounts_chf, dtype=float)), side="right")
        return bucket.astype(np.int64) + 2

    def relative_ids(self, amounts_chf, category_ids) -> np.ndarray:
        """Each amount divided by the median amount of its category among the given events."""
        amounts = np.abs(np.asarray(amounts_chf, dtype=float))
        categories = np.asarray(category_ids)
        ratio = np.ones_like(amounts)
        for c in np.unique(categories):
            hit = categories == c
            median = np.median(amounts[hit])
            if median > 0:
                ratio[hit] = amounts[hit] / median
        return np.searchsorted(self.relative_edges, ratio, side="right").astype(np.int64) + 2

    def recency_ids(self, days_before) -> np.ndarray:
        days = np.asarray(days_before, dtype=np.int64)
        if np.any(days < 0):
            raise ValueError("event dated after the as-of date")
        return np.minimum(np.floor(np.log2(1 + days)).astype(np.int64), self.recency_max_bucket) + 1

    def amount_range(self, amount_id: int) -> str:
        bucket, edges = amount_id - 2, self.amount_edges
        if bucket == 0:
            return f"< CHF {edges[0]:,.0f}"
        if bucket == len(edges):
            return f">= CHF {edges[-1]:,.0f}"
        return f"CHF {edges[bucket - 1]:,.0f}-{edges[bucket]:,.0f}"

    def to_dict(self) -> dict:
        return {"categories": self.categories, "amount_edges": self.amount_edges.tolist(),
                "recency_max_bucket": self.recency_max_bucket, "relative_edges": self.relative_edges.tolist()}

    @classmethod
    def from_dict(cls, state: dict) -> "EventTokenizer":
        return cls(state["categories"], state["amount_edges"], state["recency_max_bucket"],
                   state.get("relative_edges", config.RELATIVE_EDGES))
