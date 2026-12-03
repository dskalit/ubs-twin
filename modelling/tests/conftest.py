"""Shared fixtures (plan 06 §2)."""

from __future__ import annotations

import json
import os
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


def pytest_addoption(parser: pytest.Parser) -> None:
    """``--update-golden`` rewrites ``tests/golden/example_result.json`` (plan 06 §4); state the reason in the
    commit message."""
    parser.addoption("--update-golden", action="store_true", default=False,
                     help="rewrite the golden result files instead of comparing")


@pytest.fixture(autouse=True, scope="session")
def _strict_profiles():
    """Profile schema violations fail loudly in tests (plan 01 §9)."""
    os.environ["FINTWIN_PROFILE_STRICT"] = "1"


@pytest.fixture(scope="session")
def ledger_small() -> Path:
    """``fixtures/ledger_small.csv``: 8 months of an upload ledger with one unknown category."""
    return TESTS_DIR / "fixtures" / "ledger_small.csv"


@pytest.fixture(scope="session")
def answers_small() -> dict:
    """``fixtures/answers_small.json``: answers to every question of the questionnaire."""
    return json.loads((TESTS_DIR / "fixtures" / "answers_small.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def small_profiles(ledger_small, answers_small) -> dict:
    """Profiles built from ``ledger_small.csv`` with fixed answers (keys ``full``, ``minimal``)."""
    from fintwin.profile import ProfileInputs, build_profile

    minimal = {"about.age": 30, "about.canton": "BE", "about.employment_status": "employed",
               "money.cash_today_chf": 1000}
    return {
        "full": build_profile(ProfileInputs.from_upload(ledger_small, answers_small)),
        "minimal": build_profile(ProfileInputs.from_upload(ledger_small, minimal)),
    }


@pytest.fixture(scope="session")
def alexia_profile():
    """Dataset profile ``P00001`` built from the real ``Data/`` (integration tests only)."""
    from fintwin.profile import build_profile

    return build_profile("P00001")


@pytest.fixture(scope="session")
def example_request() -> dict:
    """``contracts/examples/scenario-request.example.json``."""
    path = REPO_ROOT / "contracts" / "examples" / "scenario-request.example.json"
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def example_result(alexia_profile, example_request) -> dict:
    """``scenario_result`` of the example request for P00001 (computed once per session)."""
    from fintwin.analysis.assemble import scenario_result

    return scenario_result(alexia_profile, example_request)
