"""Configuration files and root-path overrides of the reference layer."""

from __future__ import annotations

import json
from pathlib import Path

from fintwin.reference import catalog

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_profile_defaults_have_documented_blocks_and_valid_goal_types():
    raw = json.loads((REPO_ROOT / "modelling" / "config" / "profile_defaults.json").read_text(encoding="utf-8"))
    cfg = catalog.load_config_file("profile_defaults")
    blocks = {"health_deductible_chf", "goal_type_map", "lifestyle_multiplier", "household_defaults",
              "workload_pct_default"}
    assert set(cfg) == blocks                                              # '_comment' dropped
    for block in sorted(blocks):
        assert raw[block]["_why"].strip()
    assert {k: cfg["health_deductible_chf"][k] for k in ("adult", "young_adult", "child")} == {
        "adult": 300, "young_adult": 300, "child": 0}
    schema = json.loads((REPO_ROOT / "contracts" / "profile.schema.json").read_text(encoding="utf-8"))
    goal_types = set(schema["$defs"]["goal"]["properties"]["type"]["enum"])
    mapping = {k: v for k, v in cfg["goal_type_map"].items() if not k.startswith("_")}
    assert set(mapping.values()) <= goal_types and len(mapping) == 6


def test_goal_type_map_covers_every_goal_name_in_the_synthetic_data():
    import pandas as pd

    names = set(pd.read_csv(REPO_ROOT / "Data" / "synthetic-goals.csv")["goal_name"])
    mapping = catalog.load_config_file("profile_defaults")["goal_type_map"]
    assert names <= set(mapping)


def test_repo_root_can_be_overridden(monkeypatch, tmp_path):
    assert catalog.repo_root() == REPO_ROOT
    monkeypatch.setenv(catalog.ENV_REPO_ROOT, str(tmp_path))
    assert catalog.repo_root() == tmp_path.resolve()
    monkeypatch.delenv(catalog.ENV_REFERENCE_DIR, raising=False)
    assert catalog.reference_dir() == tmp_path.resolve() / "reference-data"
