"""Peer groups and prior construction (plan 01 §4)."""

from __future__ import annotations

import json

import numpy as np
import pytest

from fintwin.profile.ingest import list_profile_ids
from fintwin.profile.priors import (
    PEER_PRIORS_PATH,
    PeerGroupPriors,
    PeerPriors,
    age_band,
    build_peer_priors,
    load_peer_priors,
    map_status,
    stream_prior,
    write_peer_priors,
)


def test_kappa0_formula_on_constructed_population():
    # peers' monthly means 100..400, equal within variance 400 over 24 months
    rows = [(m, 400.0, 24) for m in (100.0, 200.0, 300.0, 400.0)]
    prior = stream_prior(rows, "g")
    var_means = float(np.var([100, 200, 300, 400], ddof=1))  # 16666.67
    between = var_means - 400.0 / 24
    assert prior.mu0 == pytest.approx(250.0)
    assert prior.kappa0 == pytest.approx(400.0 / between)
    assert prior.alpha0 == 3.0 and prior.beta0 == pytest.approx(400.0 * 2)
    assert prior.n_peers == 4 and prior.source_group == "g"


def test_kappa0_is_clipped_and_between_variance_is_floored():
    identical = stream_prior([(500.0, 200.0, 24)] * 5, "g")  # between floored at (0.01*500)^2 = 25 -> 8 -> clip 5
    assert identical.kappa0 == 5.0
    spread = stream_prior([(m, 1.0, 24) for m in (0.0, 1e4, 2e4)], "g")  # within/between tiny -> 1e-3
    assert spread.kappa0 == 1e-3


def test_constant_category_still_gives_a_positive_beta0():
    prior = stream_prior([(100.0, 0.0, 24)] * 3, "g")
    assert prior.beta0 > 0


def test_age_bands_and_status_fallback():
    assert [age_band(a) for a in (17, 18, 25, 26, 35, 36, 50, 51, 65, 66, 90)] == [
        "18-25", "18-25", "18-25", "26-35", "26-35", "36-50", "36-50", "51-65", "51-65", "66+", "66+"]
    assert map_status("apprentice") == "student" and map_status("retired") == "retired"


def _tiny(keys: list[str]) -> PeerPriors:
    groups = {k: PeerGroupPriors(k, k.split("|")[0], k.split("|")[1], 30) for k in keys}
    return PeerPriors(meta={}, seasonality={}, groups=groups)


def test_peer_group_fallback_order_cell_status_all():
    priors = _tiny(["employed|26-35", "employed|*", "student|*", "*|*"])
    group, level = priors.select("employed", 30)
    assert (group.key, level) == ("employed|26-35", "cell")
    group, level = priors.select("employed", 70)  # no cell for 66+ -> status level
    assert (group.key, level) == ("employed|*", "status")
    group, level = priors.select("retired", 70)  # unknown status -> everyone
    assert (group.key, level) == ("*|*", "all")
    group, level = priors.select("apprentice", 19)  # apprentice -> student
    assert (group.key, level) == ("student|*", "status")


def test_committed_priors_have_expected_groups_and_seasonality():
    priors = load_peer_priors()
    assert priors.meta["n_profiles"] == 1200
    assert priors.eligible_months("bonus") == (12,)
    assert priors.eligible_months("study_costs") == (2, 9)
    assert priors.eligible_months("unexpected_expense") == tuple(range(1, 13))
    assert priors.eligible_months("something_unknown") == tuple(range(1, 13))
    assert "*|*" in priors.groups and "student|*" in priors.groups
    assert "student|18-25" not in priors.groups  # fewer than 30 students per band
    assert all(g.size >= 30 for k, g in priors.groups.items() if k != "*|*")
    for group in priors.groups.values():
        assert set(group.streams) <= {"income_main", "rent", "health_insurance", "transport", "telecom", "utilities",
                                      "groceries", "pharmacy", "restaurants", "retail", "leisure"}
        assert set(group.events) == {"bonus", "travel", "unexpected_expense", "study_costs"}
        for prior in group.streams.values():
            assert 1e-3 <= prior.kappa0 <= 5 and prior.beta0 > 0 and prior.alpha0 == 3


def test_priors_json_round_trip(tmp_path):
    priors = load_peer_priors()
    path = write_peer_priors(priors, tmp_path / "pp.json")
    again = PeerPriors.from_json(json.loads(path.read_text(encoding="utf-8")))
    assert again == priors


def test_build_on_a_subset_keeps_rules_and_excludes():
    ids = list_profile_ids()[:150]
    priors = build_peer_priors(ids, exclude=[ids[0]])
    assert priors.meta["n_profiles"] == 149 and priors.meta["excluded"] == [ids[0]]
    assert "*|*" in priors.groups
    assert all(g.size >= 30 for k, g in priors.groups.items() if k != "*|*")
    # leave-one-out: a different population gives different priors
    full = build_peer_priors(ids)
    assert full.groups["*|*"].streams["income_main"] != priors.groups["*|*"].streams["income_main"]


def test_history_end_month_limits_peer_months():
    ids = list_profile_ids()[:60]
    cut, full = build_peer_priors(ids, history_end_month="2025-12"), build_peer_priors(ids)
    assert cut.meta["history_end_month"] == "2025-12"
    # 60 peers x 12 months of 2025 instead of x 24; every one of the 12 calendar months is eligible
    assert cut.groups["*|*"].events["unexpected_expense"].n_eligible_months == 60 * 12
    assert full.groups["*|*"].events["unexpected_expense"].n_eligible_months == 60 * 24
    # the bonus is paid only in December, so with 2025 only the 60 Decembers remain eligible
    assert cut.groups["*|*"].events["bonus"].n_eligible_months == 60
    assert cut.groups["*|*"].events["bonus"].n_occurrences == 19


@pytest.mark.slow
def test_committed_peer_priors_are_current(tmp_path):
    """Rebuilding from Data/ reproduces the committed file byte for byte."""
    path = write_peer_priors(build_peer_priors(), tmp_path / "pp.json")
    assert path.read_text(encoding="utf-8") == PEER_PRIORS_PATH.read_text(encoding="utf-8")
