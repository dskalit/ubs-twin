"""Plan 03 §6: named streams, common random numbers, no shift when events are added."""

from __future__ import annotations

import numpy as np
from engine_helpers import employed_profile, event, make_request, node

from fintwin.engine.request import enumerate_branches, parse_request
from fintwin.engine.simulate import simulate_branch
from fintwin.engine.streams import GROUPS, MonthlyStream, StreamFactory, normalise_freeze, stream
from fintwin.engine.timeline import compile_branch


def test_same_seed_same_name_identical():
    a = stream(7, "noise/groceries").standard_normal(1000)
    b = stream(7, "noise/groceries").standard_normal(1000)
    assert np.array_equal(a, b)


def test_different_names_and_seeds_are_independent():
    a = stream(7, "noise/groceries").standard_normal(20000)
    b = stream(7, "noise/leisure").standard_normal(20000)
    c = stream(8, "noise/groceries").standard_normal(20000)
    assert abs(np.corrcoef(a, b)[0, 1]) < 0.03 and abs(np.corrcoef(a, c)[0, 1]) < 0.03
    assert not np.array_equal(a, b) and not np.array_equal(a, c)


def test_monthly_draws_equal_a_block():
    n, t = 50, 12
    block = stream(3, "x").standard_normal((t, n))
    ms = MonthlyStream(3, "x", n)
    rows = np.vstack([ms.normal() for _ in range(t)])
    assert np.array_equal(block, rows)
    ub = stream(3, "u").random((t, n))
    mu = MonthlyStream(3, "u", n)
    assert np.array_equal(ub, np.vstack([mu.uniform() for _ in range(t)]))


def test_factory_streams_are_repeatable():
    f = StreamFactory(1, 10)
    assert np.array_equal(f.normal("salary/job1"), StreamFactory(1, 10).normal("salary/job1"))


def test_freeze_validation():
    assert normalise_freeze(None) == frozenset()
    assert normalise_freeze(GROUPS) == frozenset(GROUPS)
    assert normalise_freeze(["salary:job2"]) == frozenset({"salary:job2"})
    for bad in ("habit", "salary:x", "jobs"):
        try:
            normalise_freeze([bad])
        except ValueError:
            continue
        raise AssertionError(bad)


def _run(profile, tree, branch_index=1, n=200):
    request = parse_request(make_request(profile, tree, n_paths=n, horizon=24), profile)
    branch = enumerate_branches(request)[branch_index]
    return simulate_branch(profile, compile_branch(profile, branch, request), request)


def test_adding_an_event_does_not_shift_other_draws():
    """The shock tallies and salary draws of an existing source stay identical when another event is added."""
    profile = employed_profile()
    base_tree = node("root", [event("job", "start_job", 3, occupation_id="software_developer")])
    more_tree = node("root", [event("job", "start_job", 3, occupation_id="software_developer"),
                              event("gift", "one_off", 5, label="gift", amount_chf=500, direction="in"),
                              event("cut", "recurring_change", 2, label="cut", target="groceries",
                                    mode="percent", value=-20)])
    a, b = _run(profile, base_tree), _run(profile, more_tree)
    assert np.array_equal(a.tallies["salary_z:job1"], b.tallies["salary_z:job1"])
    assert np.array_equal(a.tallies["unexpected_total_chf"], b.tallies["unexpected_total_chf"])
    assert np.array_equal(a.tallies["avg_inflation"], b.tallies["avg_inflation"])
    assert np.array_equal(a.price_index, b.price_index)
