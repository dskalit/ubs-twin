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
    """Read ``engine.json``; entries are ``{"value": ..., "_why": ...}``. ``size_cap_z`` and
    ``planned_change_sd`` come from ``priors.json`` (plan 01) only."""
    with (CONFIG_DIR / "engine.json").open(encoding="utf-8") as fh:
        raw = json.load(fh)
    values = {k: v["value"] for k, v in raw.items() if not k.startswith("_")}
    why = {k: v.get("_why", "") for k, v in raw.items() if not k.startswith("_")}
    priors = catalog.load_config_file("priors")  # size_cap_z and planned_change_sd live only there (plan 01)
    values["size_cap_z"] = priors["size_cap_z"]["value"]
    values["planned_change_sd"] = {k: priors["planned_change_sd"][k] for k in ("high", "medium", "low")}
    why["size_cap_z"] = priors["size_cap_z"].get("_why", "")
    return EngineConfig(values, why)


def carryover_factor(factor: Any, category: str, factor_clip: tuple[float, float]) -> Any:
    """Personal factor used after a context change (plan 03 §7.3): ``clip(clip(factor, factor_clip) ** a, lo, hi)``
    for categories in ``context_factor_carryover`` (rent), else ``clip(factor, factor_clip)``. Works on numpy
    arrays and scalars."""
    import numpy as np

    out = np.clip(factor, *factor_clip)
    spec = load_engine_config()["context_factor_carryover"].get(category)
    if spec is None:
        return out
    return np.clip(out ** float(spec["exponent"]), *spec["clip"])
