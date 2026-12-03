"""API settings: ``modelling/config/api.json`` (plan 05 §2) and the cache folder."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MODELLING_ROOT = Path(__file__).resolve().parents[3]
CONFIG_DIR = MODELLING_ROOT / "config"
ENV_CACHE_DIR = "FINTWIN_CACHE_DIR"


@dataclass(frozen=True)
class Settings:
    """Values of ``api.json`` plus the resolved cache folder."""

    cors_origins: tuple[str, ...]
    enabled_phase: int
    cache_dir: Path
    validate_results: bool
    max_json_bytes: int
    max_upload_bytes: int


def load_settings(cache_dir: str | Path | None = None) -> Settings:
    """Read ``api.json``. ``cache_dir`` (argument, then ``$FINTWIN_CACHE_DIR``, then the config value)
    is resolved relative to ``modelling/`` when it is not absolute."""
    with (CONFIG_DIR / "api.json").open(encoding="utf-8") as fh:
        raw = json.load(fh)
    values: dict[str, Any] = {k: v["value"] for k, v in raw.items() if not k.startswith("_")}
    chosen = Path(cache_dir or os.environ.get(ENV_CACHE_DIR) or values["cache_dir"])
    if not chosen.is_absolute():
        chosen = MODELLING_ROOT / chosen
    return Settings(cors_origins=tuple(values["cors_origins"]), enabled_phase=int(values["enabled_phase"]),
                    cache_dir=chosen, validate_results=bool(values["validate_results"]),
                    max_json_bytes=int(values["max_json_bytes"]),
                    max_upload_bytes=int(values["max_upload_bytes"]))
