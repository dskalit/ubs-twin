"""Reference data layer (plan 02): sourced tables, fallbacks, citations.

The function ``lookup`` is deliberately not re-exported here (it would shadow the module
``fintwin.reference.lookup``): use ``from fintwin.reference.lookup import lookup``.

``python -m fintwin.reference.validate`` runs the validator (plan 02 §9).
"""

from fintwin.reference.catalog import GeoKey, ReferenceMissing, resolve_city
from fintwin.reference.citation import citation
from fintwin.reference.lookup import (
    LogNormalRef,
    RefValue,
    ReferenceWarning,
    distribution,
    interpolate,
    needs_fallback_warning,
    value_at,
)

__all__ = [
    "GeoKey", "LogNormalRef", "RefValue", "ReferenceMissing", "ReferenceWarning", "citation",
    "distribution", "interpolate", "needs_fallback_warning", "resolve_city", "value_at",
]
