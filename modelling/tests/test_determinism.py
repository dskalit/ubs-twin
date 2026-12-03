"""Plan 03 §13: a full ``run_request`` twice gives identical JSON bytes; seeds and branch order matter as expected."""

from __future__ import annotations

import copy

from engine_helpers import EXAMPLE_REQUEST, student_profile

from fintwin.engine.run import run_request


def doc(**kw):
    d = copy.deepcopy(EXAMPLE_REQUEST)
    d.update({"n_paths": 300, "horizon_months": 48, **kw})
    return d


def test_same_request_gives_identical_bytes():
    profile = student_profile()
    a = run_request(doc(), profile).to_json().encode()
    b = run_request(doc(), profile).to_json().encode()
    assert a == b and len(a) > 10_000


def test_clearing_caches_does_not_change_results():
    from fintwin.reference import catalog

    profile = student_profile()
    a = run_request(doc(), profile).to_json()
    catalog.clear_caches()
    b = run_request(doc(), profile).to_json()
    assert a == b


def test_seed_changes_results_and_branch_order_does_not():
    profile = student_profile()
    base = run_request(doc(), profile)
    other = run_request(doc(seed=1), profile)
    assert base.to_json() != other.to_json()
    reordered = copy.deepcopy(EXAMPLE_REQUEST)
    reordered.update({"n_paths": 300, "horizon_months": 48})
    reordered["tree"]["children"].reverse()
    swapped = run_request(reordered, profile)
    for branch_id in ("root/work_now", "root/masters/job_zurich"):
        a, b = base.by_id(branch_id).run, swapped.by_id(branch_id).run
        assert (a.net_worth == b.net_worth).all()
