"""The engine runs on a profile built from the dataset by the real profile builder."""

from __future__ import annotations

import numpy as np
from engine_helpers import EXAMPLE_REQUEST

from fintwin.engine.run import run_request
from fintwin.profile.builder import build_profile


def test_example_request_runs_on_a_built_profile():
    profile = build_profile("P00001")
    doc = dict(EXAMPLE_REQUEST, profile_id=profile.profile_id, n_paths=400, horizon_months=60)
    out = run_request(doc, profile)
    assert [o.branch.branch_id for o in out.outcomes][0] == "baseline" and len(out.outcomes) == 4
    for o in out.outcomes:
        assert np.isfinite(o.run.net_worth).all() and o.expected is not None
