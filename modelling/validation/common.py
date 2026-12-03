"""Small helpers shared by the validation scripts (plan 06 §5-§7): paths, markdown tables, NaN scan."""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

import numpy as np

VALIDATION_DIR = Path(__file__).resolve().parent
REPORTS_DIR = VALIDATION_DIR / "reports"


def non_finite(node: Any, path: str = "") -> list[str]:
    """Paths of every NaN / inf float inside a JSON-like structure."""
    if isinstance(node, (float, np.floating)):
        return [] if math.isfinite(float(node)) else [path or "/"]
    if isinstance(node, dict):
        return [p for k, v in node.items() for p in non_finite(v, f"{path}/{k}")]
    if isinstance(node, (list, tuple)):
        return [p for i, v in enumerate(node) for p in non_finite(v, f"{path}[{i}]")]
    return []


def md_table(headers: Sequence[str], rows: Iterable[Sequence[Any]]) -> str:
    """GitHub-flavoured markdown table (cells are converted with ``str``)."""
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(lines)


def write_report(name: str, text: str, out_dir: Path | None = None) -> Path:
    """Write ``reports/<name>`` (UTF-8, trailing newline) and return the path."""
    folder = out_dir or REPORTS_DIR
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(text.rstrip() + "\n", encoding="utf-8")
    return path


def pct(x: float, digits: int = 1) -> str:
    return f"{100 * x:.{digits}f} %"


def chf(x: float) -> str:
    return f"CHF {x:,.0f}"
