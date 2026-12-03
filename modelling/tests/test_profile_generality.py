"""All 1,200 synthetic profiles build without exception, finite, schema-valid, fast (plan 01 §10, 06 §5)."""

from __future__ import annotations

import math
import time

import pytest

from fintwin.profile import build_profile, list_profile_ids


def non_finite(node, path="") -> list[str]:
    if isinstance(node, float):
        return [] if math.isfinite(node) else [path]
    if isinstance(node, dict):
        return [p for k, v in node.items() for p in non_finite(v, f"{path}/{k}")]
    if isinstance(node, list):
        return [p for i, v in enumerate(node) for p in non_finite(v, f"{path}[{i}]")]
    return []


@pytest.mark.slow
def test_all_1200_profiles_build_and_validate():
    ids = list_profile_ids()
    assert len(ids) == 1200
    started = time.perf_counter()
    failures: list[str] = []
    confidence: list[float] = []
    for pid in ids:
        try:
            profile = build_profile(pid, strict=True)  # strict: raises if the profile violates the schema
            problems = non_finite(profile.to_json_dict(rounded=False))
            if problems:
                failures.append(f"{pid}: {problems[:2]}")
            confidence.append(profile.confidence.overall)
        except Exception as exc:  # the run must report every failing profile
            failures.append(f"{pid}: {type(exc).__name__}: {exc}")
    elapsed = time.perf_counter() - started
    assert failures == [], failures[:5]
    assert len(confidence) == 1200 and all(0 < c <= 1 for c in confidence)
    assert elapsed < 60, f"1,200 profiles took {elapsed:.1f} s"


@pytest.mark.parametrize("pid", ["P00002", "P00003", "P00600", "P01200"])
def test_other_personas_get_their_own_context(pid):
    profile = build_profile(pid)
    assert profile.profile_id == pid and profile.history.months_used == 24
    assert profile.peer_group.employment_status == profile.context.employment.status
