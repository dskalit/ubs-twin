"""Citation strings for sources (plan 02 §3.1)."""

from __future__ import annotations

from fintwin.reference.catalog import PLACEHOLDER_SOURCE_ID, ReferenceMissing, Source, load_sources

__all__ = ["citation", "get_source"]


def get_source(source_id: str) -> Source:
    """The ``sources.csv`` row; :class:`ReferenceMissing` if the id is unknown."""
    try:
        return load_sources()[source_id]
    except KeyError:
        raise ReferenceMissing(f"source_id {source_id!r} is not in sources.csv") from None


def citation(source_id: str) -> str:
    """``Provider — Dataset title/code — Geography — Reference period — Retrieved YYYY-MM-DD —
    URL — License`` (template of resources/data-usage-and-licenses.md). Empty parts of the
    placeholder row are shown as ``n/a``."""
    src = get_source(source_id)
    title = f"{src.dataset_title} ({src.dataset_code})" if src.dataset_code else src.dataset_title
    retrieved = f"Retrieved {src.retrieved}" if src.retrieved else ""
    parts = [src.provider, title, src.geography, src.reference_period, retrieved, src.url, src.license]
    if source_id == PLACEHOLDER_SOURCE_ID:
        parts[4] = "not retrieved"
    return " — ".join(p if p else "n/a" for p in parts)
