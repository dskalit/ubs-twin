"""Plan 03 §6, §13: common random numbers across branches."""

from __future__ import annotations

import numpy as np
from engine_helpers import employed_profile, event, make_request, node, student_profile

from fintwin.engine.run import run_request


def job(event_id, city="zurich", occupation="software_developer", offset=6):
    return event(event_id, "start_job", offset, occupation_id=occupation, city_id=city)


def test_baseline_is_identical_with_or_without_other_branches():
    profile = employed_profile()
    alone = run_request(make_request(profile, n_paths=300, horizon=48), profile)
    crowded = run_request(make_request(profile, node("root", [], [
        node("a", [job("ja")]), node("b", [event("st", "start_studies", 3, institution_id="unil", level="master",
                                                 field_id="law")]),
        node("c", [event("x", "one_off", 5, label="x", amount_chf=900)])]), n_paths=300, horizon=48), profile)
    a, b = alone.baseline.run, crowded.baseline.run
    for name in ("cash", "investments", "debt", "price_index", "inflow", "outflow", "interest"):
        assert np.array_equal(getattr(a, name), getattr(b, name)), name
    assert np.array_equal(a.item_means, b.item_means)
    assert [o.branch.branch_id for o in alone.outcomes] == ["baseline"]


def test_sibling_branches_with_alternative_jobs_share_salary_draws():
    profile = student_profile()
    tree = node("root", [event("msc", "start_studies", 4, institution_id="unil", level="master",
                               field_id="business_economics", duration_semesters=2)], [
        node("lsn", [job("grad_lsn", "lausanne", "graduate", 16)]),
        node("zh", [job("grad_zh", "zurich", "graduate", 16)]),
        node("dev", [job("dev", "bern", "software_developer", 16)])])
    out = run_request(make_request(profile, tree, n_paths=500, horizon=48), profile)
    z = [out.by_id(f"root/{k}").run.tallies["salary_z:job1"] for k in ("lsn", "zh", "dev")]
    assert np.array_equal(z[0], z[1]) and np.array_equal(z[0], z[2])
    assert abs(z[0].mean()) < 0.15 and 0.85 < z[0].std() < 1.15
    # shared habits and macro too: the price index and the unexpected-expense tally are identical
    runs = [out.by_id(f"root/{k}").run for k in ("lsn", "zh", "dev")]
    assert np.array_equal(runs[0].price_index, runs[1].price_index)
    assert np.array_equal(runs[0].tallies["unexpected_total_chf"], runs[2].tallies["unexpected_total_chf"])


def test_job_streams_are_keyed_by_slot_not_by_event_id():
    """Two branches whose jobs differ only in the event id are identical, path by path."""
    profile = employed_profile()
    tree = node("root", [], [node("a", [job("alpha")]), node("b", [job("beta")])])
    out = run_request(make_request(profile, tree, n_paths=300, horizon=36), profile)
    a, b = out.by_id("root/a").run, out.by_id("root/b").run
    assert np.array_equal(a.net_worth, b.net_worth)
    assert np.array_equal(a.tallies["months_unemployed"], b.tallies["months_unemployed"])


def test_job_loss_draws_are_shared_between_sibling_jobs():
    profile = employed_profile()
    tree = node("root", [], [node("a", [job("ja", "zurich", "cook")]), node("b", [job("jb", "zurich", "cook")]),
                             node("c", [job("jc", "zurich", "cook", 18)])])
    out = run_request(make_request(profile, tree, n_paths=2000, horizon=48), profile)
    a, b = out.by_id("root/a").run, out.by_id("root/b").run
    assert np.array_equal(a.tallies["job_loss_occurred"], b.tallies["job_loss_occurred"])
    # a later start of the same job slot uses the same hazard stream: losses in common paths overlap strongly
    c = out.by_id("root/c").run
    both = (a.tallies["job_loss_occurred"] > 0) & (c.tallies["job_loss_occurred"] > 0)
    assert both.sum() > 0.3 * min((a.tallies["job_loss_occurred"] > 0).sum(), (c.tallies["job_loss_occurred"] > 0).sum())
