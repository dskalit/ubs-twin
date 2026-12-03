"""Engine configuration (``modelling/config/engine.json``, plan 03 §11)."""

from __future__ import annotations

import functools
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fintwin.reference import catalog

CONFIG_DIR = Path(__file__).resolve().parents[3] / "config"


@dataclass(frozen=True)
class EngineConfig:
    """Values of ``engine.json`` (the ``_why`` texts are in the file)."""

    values: dict[str, Any]
    why: dict[str, str]

    def __getitem__(self, key: str) -> Any:
        return self.values[key]

    def why_of(self, key: str) -> str:
        return self.why.get(key, "")


@functools.lru_cache(maxsize=1)
def load_engine_config() -> EngineConfig:
    """Read ``engine.json``; entries are ``{"value": ..., "_why": ...}``. ``priors.json`` (plan 01),
    if present, overrides ``size_cap_z`` and ``planned_change_sd``."""
    with (CONFIG_DIR / "engine.json").open(encoding="utf-8") as fh:
        raw = json.load(fh)
    values = {k: v["value"] for k, v in raw.items() if not k.startswith("_")}
    why = {k: v.get("_why", "") for k, v in raw.items() if not k.startswith("_")}
    try:
        priors = catalog.load_config_file("priors")
    except FileNotFoundError:
        priors = {}
    for key in ("size_cap_z", "planned_change_sd"):
        if key in priors:
            values[key] = priors[key]
    return EngineConfig(values, why)
