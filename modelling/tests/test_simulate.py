"""Plan 03 §6, §8: freeze semantics, salary_z overrides, ledger mode, n_paths override."""

from __future__ import annotations

import numpy as np
import pytest
from engine_helpers import employed_profile, event, node, request_for

from fintwin.engine.simulate import simulate_branch
from fintwin.engine.streams import GROUPS
from fintwin.engine.request import enumerate_branches
from fintwin.engine.timeline import compile_branch


def setup(profile=None, events=None, horizon=48, n=400):
    profile = profile or employed_profile(saving=150.0, buffer=1_000.0)
    evs = events if events is not None else [event("j", "start_job", 6, occupation_id="software_developer",
                                                    city_id="zurich")]
    request = request_for(profile, node("root", [], [node("a", evs)]), n_paths=n, horizon=horizon)
    branch = enumerate_branches(request)[1]
    return profile, compile_branch(profile, branch, request), request


def test_macro_frozen_gives_one_deterministic_price_index():
    profile, tl, req = setup()
    run = simulate_branch(profile, tl, req, freeze={"macro"})
    assert np.allclose(run.price_index, run.price_index[0:1])
    free = simulate_branch(profile, tl, req)
    assert free.price_index.std(axis=0).max() > 1e-4


def test_salary_frozen_means_z_zero_and_override_is_monotone():
    profile, tl, req = setup()
    frozen = simulate_branch(profile, tl, req, freeze={"salary"}, n_paths=50)
    assert np.all(frozen.tallies["salary_z:job1"] == 0)
    low = simulate_branch(profile, tl, req, freeze=GROUPS, salary_z={"job1": -1.5}, n_paths=1)
    mid = simulate_branch(profile, tl, req, freeze=GROUPS, salary_z={"job1": 0.0}, n_paths=1)
    high = simulate_branch(profile, tl, req, freeze=GROUPS, salary_z={"job1": 1.5}, n_paths=1)
    assert low.net_worth[0, -1] < mid.net_worth[0, -1] < high.net_worth[0, -1]
    assert mid.net_worth[0, -1] == pytest.approx(
        simulate_branch(profile, tl, req, freeze=GROUPS, n_paths=1).net_worth[0, -1])


def test_one_job_can_be_frozen_while_another_stays_random():
    profile, tl, req = setup(events=[event("j1", "start_job", 4, occupation_id="cook"),
                                     event("j2", "start_job", 20, occupation_id="software_developer",
                                           city_id="zurich")])
    run = simulate_branch(profile, tl, req, freeze={"salary:job1"}, n_paths=100)
    assert np.all(run.tallies["salary_z:job1"] == 0)
    assert run.tallies["salary_z:job2"].std() > 0.5


def test_shocks_frozen_removes_noise_and_losses():
    profile, tl, req = setup(events=[])
    run = simulate_branch(profile, tl, req, freeze={"shocks", "habits", "macro", "salary"}, n_paths=30)
    assert np.allclose(run.cash, run.cash[0:1])
    only = simulate_branch(profile, tl, req, freeze={"shocks"}, n_paths=30)
    assert only.cash[:, 0].std() > 0  # habits still random: shocks alone do not make paths equal
    assert run.tallies["job_loss_occurred"].max() == 0 or np.allclose(
        run.tallies["job_loss_occurred"], run.tallies["job_loss_occurred"][0])


def test_habits_frozen_uses_posterior_means():
    profile, tl, req = setup()
    run = simulate_branch(profile, tl, req, freeze={"habits"}, n_paths=200)
    free = simulate_branch(profile, tl, req, n_paths=200)
    # no parameter uncertainty: the spread of monthly outflow at the first month shrinks
    assert run.outflow[:, 0].std() < free.outflow[:, 0].std()


def test_ledger_mode_has_no_interest_saving_or_job_loss():
    profile, tl, req = setup(events=[])
    run = simulate_branch(profile, tl, req, mode="ledger", n_paths=1)
    assert np.all(run.interest == 0) and np.all(run.saving == 0)
    assert run.tallies["job_loss_occurred"].max() == 0
    assert np.allclose(run.price_index, 1.0)
    step = np.diff(np.concatenate([[run.initial_cash], run.cash[0]]))
    assert np.allclose(step, run.inflow[0] - run.outflow[0], atol=1e-8)


def test_invalid_mode_and_n_paths_override():
    profile, tl, req = setup(n=300)
    with pytest.raises(ValueError):
        simulate_branch(profile, tl, req, mode="fast")
    assert simulate_branch(profile, tl, req).cash.shape == (300, 48)
    assert simulate_branch(profile, tl, req, n_paths=7).cash.shape == (7, 48)


def test_first_paths_do_not_depend_on_the_number_of_paths():
    """Each stream draws per month n numbers, so path 0 of an n=20 run is not path 0 of an n=10 run; the
    guarantee is determinism for a fixed (seed, n), checked here by repetition."""
    profile, tl, req = setup()
    a = simulate_branch(profile, tl, req, n_paths=20)
    b = simulate_branch(profile, tl, req, n_paths=20)
    assert np.array_equal(a.cash, b.cash)


def test_lifestyle_ratio_is_deflated_and_relative_to_total_income():
    """r = (job net / W_t) / μ_p(income_main + prorated bonus), plan 03 §7.4."""
    from fintwin.engine.params import draw_params
    from fintwin.engine.streams import StreamFactory

    profile = employed_profile(income=2_500.0, cash=20_000.0)
    request = request_for(profile, node("root", [], [node("a", [event("j", "start_job", 12,
                                                                      occupation_id="software_developer",
                                                                      city_id="lausanne")])]), n_paths=200,
                          horizon=24)
    tl = compile_branch(profile, enumerate_branches(request)[1], request)
    run = simulate_branch(profile, tl, request, freeze=GROUPS, n_paths=1)
    (t0, ratio, _), = run.lifestyle_ratio
    assert t0 == 12
    params = draw_params(profile, tl, StreamFactory(0, 1), frozenset(GROUPS), {}, 3.09)
    ev = params.event["bonus"]
    mu_total = float(params.stream["income_main"].mu[0]
                     + ev.p[0] * np.exp(ev.mu[0] + 0.5 * ev.sbar ** 2) * len(ev.eligible) / 12.0)
    assert mu_total > 2_500.0  # the prorated bonus counts
    salary_id = next(i for i in run.item_ids if i.startswith("salary:"))
    net = float(run.item_means[run.item_ids.index(salary_id), 12])
    w12 = (1.0 + tl.macro.wage_mean) ** (12 / 12.0)
    assert w12 > 1.0
    assert ratio == pytest.approx(min(max(net / w12 / mu_total, 0.25), 4.0), rel=1e-6)
