"""Plan 03 §3: branch enumeration, ids, ordering, every validation error and the warning."""

from __future__ import annotations

import copy

import pytest
from engine_helpers import EXAMPLE_REQUEST, event, make_request, node, student_profile

from fintwin.engine.errors import RequestError
from fintwin.engine.request import enumerate_branches, parse_request


@pytest.fixture(scope="module")
def profile():
    return student_profile()


def parse(profile, tree, **kw):
    return parse_request(make_request(profile, tree, **kw), profile)


def one_off(event_id, offset=1, amount=100):
    return event(event_id, "one_off", offset, label="x", amount_chf=amount)


def test_example_request_branches(profile):
    request = parse_request(copy.deepcopy(EXAMPLE_REQUEST), profile)
    branches = enumerate_branches(request)
    assert [b.branch_id for b in branches] == ["baseline", "root/work_now", "root/masters/job_lausanne",
                                               "root/masters/job_zurich"]
    assert branches[0].events == () and branches[0].is_baseline
    zurich = branches[3]
    assert [e.id for e in zurich.events] == ["msc_unil", "move_zh", "grad_job_zh"]  # sorted, ties in order
    assert zurich.label_path == ("Today", "Master's at UNIL", "Then a job in Zurich")
    assert zurich.node_ids == ("root", "masters", "job_zurich")


def test_defaults(profile):
    request = parse(profile, node("root"), n_paths=500)
    assert request.start_month == "2027-01"  # as_of 2026-12 + 1
    assert request.horizon_months == 60 and request.seed == 0 and request.options.quantiles == (5, 25, 50, 75, 95)
    doc = {"schema_version": "1.0.0", "profile_id": "P00001", "tree": node("root")}
    bare = parse_request(doc, profile)
    assert (bare.horizon_months, bare.n_paths, bare.seed) == (120, 2000, 0)


def test_root_without_events_or_children_is_the_baseline_only(profile):
    branches = enumerate_branches(parse(profile, node("root")))
    assert [b.branch_id for b in branches] == ["baseline"]


def test_root_with_events_only_is_one_branch(profile):
    branches = enumerate_branches(parse(profile, node("root", [one_off("a")])))
    assert [b.branch_id for b in branches] == ["baseline", "root"]


def test_events_sorted_by_start_month_ties_root_to_leaf(profile):
    tree = node("root", [one_off("late", 10), one_off("tie_root", 5)],
                [node("kid", [one_off("tie_kid", 5), one_off("early", 2)])])
    branch = enumerate_branches(parse(profile, tree))[1]
    assert [e.id for e in branch.events] == ["early", "tie_root", "tie_kid", "late"]


@pytest.mark.parametrize("mutate, fragment", [
    (lambda d: d["tree"]["children"].append(node("root")), "duplicate node id 'root'"),
    (lambda d: d["tree"].update(id="baseline"), "reserved"),
    (lambda d: d["tree"].update(id="Bad Id"), "tree/id"),
    (lambda d: d.update(profile_id="P99999"), "profile"),
    (lambda d: d.update(n_paths=100), "n_paths"),
    (lambda d: d.update(horizon_months=6), "horizon_months"),
    (lambda d: d.update(unknown_field=1), "unknown_field"),
])
def test_invalid_requests(profile, mutate, fragment):
    doc = make_request(profile, node("root", [], [node("a", [one_off("e1")])]))
    mutate(doc)
    with pytest.raises(RequestError) as err:
        parse_request(doc, profile)
    assert fragment in str(err.value)


def test_duplicate_event_ids_across_nodes(profile):
    tree = node("root", [one_off("same")], [node("a", [one_off("same")])])
    with pytest.raises(RequestError, match="duplicate event id"):
        parse(profile, tree)


def test_event_start_outside_horizon_names_node_and_event(profile):
    with pytest.raises(RequestError, match=r"node 'root', event 'late'.*outside the horizon"):
        parse(profile, node("root", [one_off("late", 60)]), horizon=60)


@pytest.mark.parametrize("template, params, fragment", [
    ("start_job", {"occupation_id": "astronaut"}, "occupation_id"),
    ("start_job", {}, "required parameter 'occupation_id'"),
    ("start_job", {"occupation_id": "cook", "workload_pct": 5}, "at least 10"),
    ("start_job", {"occupation_id": "cook", "workload_pct": 50.5}, "whole number"),
    ("start_job", {"occupation_id": "cook", "relocate": "yes"}, "true or false"),
    ("start_job", {"occupation_id": "cook", "extra": 1}, "unknown parameter"),
    ("move", {"city_id": "atlantis"}, "city_id"),
    ("one_off", {"label": "x", "amount_chf": 0}, "at least 1"),
    ("one_off", {"label": "x", "amount_chf": 5, "direction": "sideways"}, "direction"),
    ("start_studies", {"institution_id": "unil", "level": "master", "field_id": "business_economics",
                       "side_income_mode": "fixed"}, "side_income_monthly_chf is required"),
    ("recurring_change", {"label": "x", "target": "new_item", "mode": "percent", "value": 10}, "percentage needs"),
    ("recurring_change", {"label": "x", "target": "groceries", "mode": "percent", "value": 300}, "between -100"),
    ("recurring_change", {"label": "x", "target": "salary", "mode": "amount", "value": 5}, "target"),
    ("have_child", {}, "phase 3"),
    ("buy_home", {}, "required parameter 'price_chf'"),
    ("change_workload", {"workload_pct": 5}, "at least 10"),
    ("career_break", {"duration_months": 0}, "at least 1"),
    ("invest_monthly", {"amount_chf": 100, "risk_tolerance": "yolo"}, "risk_tolerance"),
    ("time_travel", {}, "unknown template"),
])
def test_invalid_event_params(profile, template, params, fragment):
    tree = node("root", [event("e1", template, 1, **params)])
    with pytest.raises(RequestError, match=fragment):
        parse(profile, tree)


def test_error_codes(profile):
    with pytest.raises(RequestError) as err:
        parse(profile, node("root", [event("e1", "time_travel", 1)]))
    assert err.value.code == "UNKNOWN_TEMPLATE"
    with pytest.raises(RequestError) as err:
        parse(profile, node("root", [event("e1", "move", 1, city_id="atlantis")]))
    assert err.value.code == "INVALID_PARAMS"


def test_too_many_branches(profile):
    tree = node("root", [], [node(f"c{i}", [one_off(f"e{i}")]) for i in range(17)])
    with pytest.raises(RequestError, match="17 children.*at most 16") as err:
        parse(profile, tree)
    assert err.value.code == "TOO_MANY_BRANCHES"
    deep = node("root", [], [node(f"m{i}", [], [node(f"m{i}c{j}", [one_off(f"e{i}_{j}")]) for j in range(9)])
                             for i in range(2)])
    with pytest.raises(RequestError, match="18 branches") as err:
        parse(profile, deep)
    assert err.value.code == "TOO_MANY_BRANCHES"
    ok = node("root", [], [node(f"c{i}", [one_off(f"e{i}")]) for i in range(16)])
    assert len(enumerate_branches(parse(profile, ok))) == 17  # baseline + 16


def test_too_many_events_per_branch(profile):
    tree = node("root", [one_off(f"a{i}") for i in range(7)], [node("kid", [one_off(f"b{i}") for i in range(6)])])
    with pytest.raises(RequestError, match="13 events"):
        parse(profile, tree)


def test_child_starts_before_parent_warning(profile):
    tree = node("root", [], [node("parent", [one_off("p", 10)], [node("kid", [one_off("k", 4)]),
                                                                  node("late", [one_off("l", 12)])])])
    branches = enumerate_branches(parse(profile, tree))
    by_id = {b.branch_id: b for b in branches}
    warn = by_id["root/parent/kid"].warnings
    assert warn and warn[0][0] == "CHILD_STARTS_BEFORE_PARENT" and "'kid'" in warn[0][1] and "'parent'" in warn[0][1]
    assert by_id["root/parent/late"].warnings == ()


def test_template_defaults_are_filled(profile):
    request = parse(profile, node("root", [event("j", "start_job", 1, occupation_id="cook")]))
    params = request.tree.events[0].params
    assert params["workload_pct"] == 100 and params["relocate"] is False and params["keep_current_income"] is False


def test_start_month_must_be_after_as_of_month(profile):
    for bad in ("2026-12", "2026-01"):
        with pytest.raises(RequestError) as exc:
            parse(profile, node("root"), start_month=bad)
        assert exc.value.code == "START_BEFORE_PROFILE"
    assert parse(profile, node("root"), start_month="2027-01").start_month == "2027-01"
