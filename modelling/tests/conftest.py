"""Shared fixtures (plan 06 §2)."""

from __future__ import annotations

import importlib
import json
import shutil
from pathlib import Path

import pytest

from fintwin.reference import catalog

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parents[1]
FIXTURE_REFERENCE_DIR = TESTS_DIR / "fixtures" / "reference"


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture
def reference_dir(monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the reference loader to ``tests/fixtures/reference/`` (``FINTWIN_REFERENCE_DIR``)."""
    monkeypatch.setenv(catalog.ENV_REFERENCE_DIR, str(FIXTURE_REFERENCE_DIR))
    catalog.clear_caches()
    yield FIXTURE_REFERENCE_DIR
    catalog.clear_caches()


@pytest.fixture
def reference_copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A writable copy of the fixture folder, used as the reference folder (for error cases)."""
    target = tmp_path / "reference"
    shutil.copytree(FIXTURE_REFERENCE_DIR, target)
    monkeypatch.setenv(catalog.ENV_REFERENCE_DIR, str(target))
    catalog.clear_caches()
    yield target
    catalog.clear_caches()


def _profile_builder():
    """``fintwin.profile.build_profile`` once milestone M2 exists, else skip."""
    try:
        module = importlib.import_module("fintwin.profile")
    except ImportError:  # pragma: no cover
        module = None
    builder = getattr(module, "build_profile", None)
    if builder is None:
        pytest.skip("profile builder (plan 01, milestone M2) is not implemented yet")
    return builder


@pytest.fixture
def small_profiles():
    """Profiles built from ``fixtures/ledger_small.csv`` with fixed answers (needs M2)."""
    _profile_builder()
    pytest.skip("fixtures/ledger_small.csv arrives with milestone M2")


@pytest.fixture
def alexia_profile():
    """Dataset profile ``P00001`` built from the real ``Data/`` (needs M2)."""
    _profile_builder()
    pytest.skip("dataset profile building arrives with milestone M2")


@pytest.fixture(scope="session")
def example_request() -> dict:
    """``contracts/examples/scenario-request.example.json``."""
    path = REPO_ROOT / "contracts" / "examples" / "scenario-request.example.json"
    return json.loads(path.read_text(encoding="utf-8"))
