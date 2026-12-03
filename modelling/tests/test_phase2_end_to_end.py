"""All four phase-2 templates in one request: schema-valid result, determinism, API catalogue (plan 03 §4.6)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from engine_helpers import employed_profile, event, make_request, node
from jsonschema import Draft202012Validator

from fintwin.analysis.assemble import scenario_result

SCHEMA = json.loads((Path(__file__).resolve().parents[2] / "contracts" / "scenario-result.schema.json")
                    .read_text("utf-8"))
HOME = dict(price_chf=650_000, city_id="lausanne", property_type="apartment", rooms="3", down_payment_chf=150_000)


def request(profile, n_paths=200):
    tree = node("root", [], [
        node("part_time", [event("w", "change_workload", 6, workload_pct=80)]),
        node("sabbatical", [event("b", "career_break", 6, duration_months=9)]),
        node("invest", [event("i", "invest_monthly", 0, amount_chf=600, risk_tolerance="high")]),
        node("home", [event("h", "buy_home", 12, **HOME)]),
        node("all", [event("w2", "change_workload", 3, workload_pct=90),
                     event("b2", "career_break", 15, duration_months=6),
                     event("i2", "invest_monthly", 2, amount_chf=300),
                     event("h2", "buy_home", 24, **{**HOME, "down_payment_chf": 50_000})]),
    ])
    return make_request(profile, tree, horizon=60, n_paths=n_paths)


@pytest.fixture(scope="module")
def profile():
    return employed_profile(cash=200_000.0, income=9_000.0)


@pytest.fixture(scope="module")
def result(profile):
    return scenario_result(profile, request(profile), analysis_n_paths=200)


def test_result_with_all_four_templates_is_schema_valid(result):
    errors = [f"{list(e.absolute_path)}: {e.message[:150]}" for e in Draft202012Validator(SCHEMA).iter_errors(result)]
    assert errors == []
    json.dumps(result, allow_nan=False)
    by_id = {b["branch_id"]: b for b in result["branches"]}
    assert set(by_id) == {"baseline", "root/part_time", "root/sabbatical", "root/invest", "root/home", "root/all"}
    assert {k: b["status"] for k, b in by_id.items()} == {
        "baseline": "ok", "root/part_time": "ok", "root/sabbatical": "ok", "root/invest": "ok",
        "root/home": "ok", "root/all": "infeasible"}
    assert sorted(e["template"] for e in by_id["root/all"]["events"]) == [
        "buy_home", "career_break", "change_workload", "invest_monthly"]


def test_templates_are_explained(result):
    home = next(b for b in result["branches"] if b["branch_id"] == "root/home")
    ids = {li["item_id"] for li in home["expected_path"]["line_items"]}
    assert {"mortgage_interest:h", "mortgage_amortisation:h", "home_maintenance:h", "down_payment:h"} <= ids
    sources = {s["source_id"] for s in result["sources"]}
    assert {"snb_mortgage_rates_2026", "finma_aufsichtsmitteilung_02_2025", "pictet_swiss_shares_bonds_2025"} <= sources
    assert any(a["name"].startswith("purchase costs") for a in result["assumptions"])
    assert any("equity" in m.lower() for b in result["branches"] for m in b["messages"])


def test_deterministic(profile, result):
    again = scenario_result(profile, request(profile), analysis_n_paths=200)
    assert json.dumps(again, sort_keys=True) == json.dumps(result, sort_keys=True)


def test_catalogue_lists_phase_two_and_matches_the_engine():
    from fintwin.events.base import event_catalog
    from fintwin.events.registry import implemented_templates

    catalog = event_catalog()
    assert {"change_workload", "career_break", "invest_monthly", "buy_home"} <= set(implemented_templates())
    assert set(implemented_templates()) == {t for t, d in catalog.items() if d["phase"] <= 2}
    doc = json.loads((Path(__file__).resolve().parents[2] / "contracts" / "event-catalog.json").read_text("utf-8"))
    assert doc["schema_version"] == "1.2.0"
    for t in ("change_workload", "career_break", "invest_monthly", "buy_home"):
        assert catalog[t]["label"] and catalog[t]["description"] and catalog[t]["effects"]
        assert all(p.get("label") for p in catalog[t]["params"])


def test_api_runs_phase_two_events_and_rejects_invalid_params(tmp_path):
    from fastapi.testclient import TestClient

    from fintwin.api.app import create_app

    client = TestClient(create_app(tmp_path))  # the real engine
    assert client.post("/profiles/dataset/P00001").status_code == 200
    ids = [t["id"] for t in client.get("/catalog/events").json()["templates"]]
    assert {"change_workload", "career_break", "invest_monthly", "buy_home"} <= set(ids)

    def post(events):
        doc = {"schema_version": "1.0.0", "profile_id": "P00001", "horizon_months": 24, "n_paths": 200,
               "tree": {"id": "root", "label": "Today", "events": events, "children": []}}
        return client.post("/scenarios/run", content=json.dumps(doc).encode(),
                           headers={"content-type": "application/json"})

    ok = post([event("h", "buy_home", 3, **HOME), event("i", "invest_monthly", 0, amount_chf=100)])
    assert ok.status_code == 200, ok.content[:400]
    assert [e for e in Draft202012Validator(SCHEMA).iter_errors(ok.json())] == []
    assert {b["branch_id"]: b["status"] for b in ok.json()["branches"]}["root"] == "infeasible"  # a student
    for events in ([event("h", "buy_home", 3, **{**HOME, "down_payment_chf": 900_000})],
                   [event("w", "change_workload", 3, workload_pct=5)],
                   [event("b", "career_break", 3, duration_months=99)],
                   [event("i", "invest_monthly", 3, amount_chf=0)]):
        bad = post(events)
        assert bad.status_code == 422 and bad.json()["error"]["code"] == "INVALID_PARAMS", bad.content[:300]
