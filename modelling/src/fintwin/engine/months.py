"""Month arithmetic on ``YYYY-MM`` strings (plan 00 §4: months are strings at interfaces, indices inside)."""

from __future__ import annotations

import re

_MONTH_RE = re.compile(r"^([0-9]{4})-(0[1-9]|1[0-2])$")


def month_index(month: str) -> int:
    """``'2027-03'`` -> absolute month number ``2027 * 12 + 2``."""
    m = _MONTH_RE.match(month)
    if not m:
        raise ValueError(f"not a YYYY-MM month: {month!r}")
    return int(m.group(1)) * 12 + int(m.group(2)) - 1


def month_str(index: int) -> str:
    """Inverse of :func:`month_index`."""
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def add_months(month: str, k: int) -> str:
    return month_str(month_index(month) + k)


def months_between(first: str, second: str) -> int:
    """Number of months from ``first`` to ``second`` (negative if ``second`` is earlier)."""
    return month_index(second) - month_index(first)


def month_list(start: str, count: int) -> list[str]:
    base = month_index(start)
    return [month_str(base + k) for k in range(count)]
