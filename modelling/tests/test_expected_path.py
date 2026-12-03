"""Plan 03 §9, §13: all-frozen simulation equals the expected path; traces cover every item."""

from __future__ import annotations

import numpy as np
from engine_helpers import EXAMPLE_REQUEST, employed_profile, event, make_request, node, student_profile

from fintwin.engine.expected import expected_path
from fintwin.engine.request import enumerate_branches, parse_request
from fintwin.engine.run import run_request
from fintwin.engine.simulate import simulate_branch
from fintwin.engine.streams import GROUPS
from fintwin.engine.timeline import compile_branch

DEBT = {"debt_id": "D1", "type": "car_loan", "principal_chf": 8_000.0, "annual_interest_rate": 0.04,
        "monthly_payment_chf": 300.0}


def prepared(profile, doc):
    request = parse_request(doc, profile)
    return [(b, compile_branch(profile, b, request)) for b in enumerate_branches(request)], request


def test_all_frozen_simulation_equals_the_expected_path_for_any_path_count():
    profile = employed_profile(saving=200.0, buffer=1_500.0, debts=[DEBT], cash=2_000.0)
    tree = node("root", [], [node("a", [event("j", "start_job", 5, occupation_id="software_developer",
                                              city_id="zurich", relocate=True),
                                        event("x", "one_off", 8, label="x", amount_chf=4_000)])])
    items, request = prepared(profile, make_request(profile, tree, n_paths=250, horizon=48))
    for _, timeline in items:
        expected = expected_path(profile, timeline, request)
        many = simulate_branch(profile, timeline, request, freeze=GROUPS, n_paths=40)
        for name in ("cash", "investments", "net_worth"):
            ref = getattr(expected.run, name)[0]
            assert np.allclose(getattr(many, name), ref[None, :], rtol=0, atol=1e-9), (timeline.branch_id, name)
        assert np.allclose(expected.cash, expected.run.cash[0]) and np.allclose(expected.net_worth,
                                                                                   expected.run.net_worth[0])


def test_expected_path_is_deterministic_and_independent_of_seed_and_n_paths():
    profile = student_profile()
    doc = dict(EXAMPLE_REQUEST, n_paths=300, horizon_months=60)
    items, request = prepared(profile, doc)
    other = request.with_n_paths(700)
    for _, timeline in items:
        a = expected_path(profile, timeline, request)
        b = expected_path(profile, timeline, other)
        assert np.array_equal(a.cash, b.cash)
        assert np.array_equal(a.run.item_means, b.run.item_means)


def test_every_line_item_has_segments_covering_its_active_months():
    profile = student_profile()
    out = run_request(dict(EXAMPLE_REQUEST, n_paths=250, horizon_months=60), profile)
    for o in out.outcomes:
        for li in o.expected.line_items:
            assert li.segments, li.item_id
            covered = np.zeros(o.timeline.T, dtype=bool)
            for seg in li.segments:
                assert seg.formula and seg.inputs is not None and 0 <= seg.from_t < seg.to_t <= o.timeline.T
                covered[seg.from_t:seg.to_t] = True
            assert covered[np.abs(li.values) > 1e-9].all(), li.item_id
            for seg in li.segments:
                for inp in seg.inputs:
                    if inp.origin in ("reference", "rule"):
                        assert inp.source_id and inp.quality and inp.fallback_level, (li.item_id, inp.name)


def test_expected_path_labels_and_months():
    profile = student_profile()
    out = run_request(dict(EXAMPLE_REQUEST, n_paths=250, horizon_months=36), profile)
    ep = out.by_id("root/work_now").expected
    assert ep.months[0] == "2027-01" and len(ep.months) == 36 and ep.cash.shape == (36,)
    ids = [li.item_id for li in ep.line_items]
    assert "salary:job_now" in ids and len(ids) == len(set(ids))
    salary = next(li for li in ep.line_items if li.item_id == "salary:job_now")
    assert salary.class_ == "income" and salary.direction == "in" and salary.values[0] > 3_000


def test_option_can_skip_the_expected_path():
    profile = student_profile()
    doc = dict(EXAMPLE_REQUEST, n_paths=250, horizon_months=36,
               options={"include_expected_path": False})
    out = run_request(doc, profile)
    assert all(o.expected is None for o in out.outcomes)
