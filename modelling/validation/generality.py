"""Generality run (plan 06 §5): the twin works for every synthetic user, not only the demo persona.

Step 1 builds the profile of all 1,200 synthetic users. Step 2 runs a standard decision tree (baseline,
``start_job``, ``move``) for 100 users drawn with seed 0 and checks the full result.

    python modelling/validation/generality.py [--n-profiles N] [--n-users N] [--n-paths N]

Writes ``reports/generality.md``. Pass: 0 exceptions, 0 schema failures, 0 NaN/inf, 0 accounting-identity
violations. Nothing here changes the model.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
from jsonschema import Draft202012Validator

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import REPORTS_DIR, md_table, non_finite, pct, write_report  # noqa: E402

from fintwin.analysis.assemble import scenario_result  # noqa: E402
from fintwin.engine.run import run_request  # noqa: E402
from fintwin.profile import build_profile, list_profile_ids  # noqa: E402
from fintwin.profile.builder import schema_errors  # noqa: E402
from fintwin.reference import catalog  # noqa: E402
from fintwin.rng import named_stream  # noqa: E402

DRAW_SEED = 0
IDENTITY_TOL = 1e-7  # CHF; plan 03 §7.7
#: occupations drawn per employment status for ``start_job`` (all exist in reference-data occupations)
OCCUPATIONS = {
    "employed": ("commercial_employee", "accountant", "software_developer", "project_manager", "nurse"),
    "part_time": ("administrative_assistant", "retail_sales_assistant", "childcare_worker", "nurse"),
    "self_employed": ("project_manager", "graphic_designer", "carpenter", "marketing_specialist"),
    "unemployed": ("commercial_employee", "logistics_worker", "customer_service_agent", "cook"),
    "retired": ("administrative_assistant", "customer_service_agent", "retail_sales_assistant"),
}


# ---------------------------------------------------------------------------------------------
# step 1: profiles
# ---------------------------------------------------------------------------------------------

def run_profiles(ids: list[str]) -> dict[str, Any]:
    """Build every profile; record exceptions, schema problems, NaN/inf, warnings, fallback levels."""
    out: dict[str, Any] = {"n": len(ids), "exceptions": [], "schema": [], "nan": [], "warning_codes": Counter(),
                           "warning_profiles": Counter(), "fallback": Counter(), "status": Counter(),
                           "months": Counter(), "times": []}
    for pid in ids:
        t0 = time.perf_counter()
        try:
            profile = build_profile(pid, strict=False)
            doc = profile.to_json_dict(rounded=False)
            problems = schema_errors(profile.to_json_dict())
            if problems or any(w.code == "SCHEMA_INVALID" for w in profile.warnings):
                out["schema"].append((pid, problems[:2]))
            bad = non_finite(doc)
            if bad:
                out["nan"].append((pid, bad[:2]))
            codes = Counter(w.code for w in profile.warnings)
            out["warning_codes"].update(codes)
            out["warning_profiles"].update(codes.keys())
            out["fallback"][profile.peer_group.fallback_level] += 1
            out["status"][profile.context.employment.status] += 1
            out["months"][profile.history.months_used] += 1
        except Exception as exc:  # the run must report every failing profile, not stop at the first
            out["exceptions"].append((pid, f"{type(exc).__name__}: {exc}"))
        out["times"].append(time.perf_counter() - t0)
    return out


# ---------------------------------------------------------------------------------------------
# step 2: standard tree
# ---------------------------------------------------------------------------------------------

def draw_users(ids: list[str], n: int, seed: int = DRAW_SEED) -> list[str]:
    """``n`` ids drawn without replacement (named stream, sorted for stability)."""
    rng = named_stream(seed, "validation.generality.users")
    pick = rng.choice(len(ids), size=min(n, len(ids)), replace=False)
    return [ids[i] for i in sorted(pick)]


def standard_request(profile, n_paths: int, seed: int = 0) -> tuple[dict, dict]:
    """The standard tree of plan 06 §5.2 and the choices made for this user.

    Job: ``graduate`` for students; otherwise the user's own occupation if known, else a status-matched
    occupation drawn from ``OCCUPATIONS`` with a per-user named stream. Move: a city other than the user's
    own, drawn from the 15 cities of the reference table.
    """
    pid, status = profile.profile_id, profile.context.employment.status
    rng = named_stream(DRAW_SEED, f"validation.generality.tree.{pid}")
    if status == "student":
        occupation = "graduate"
    elif profile.context.employment.occupation_id:
        occupation = profile.context.employment.occupation_id
    else:
        options = OCCUPATIONS.get(status, OCCUPATIONS["employed"])
        occupation = options[int(rng.integers(len(options)))]
    cities = sorted(catalog.catalogue_ids("geo"))
    others = [c for c in cities if c != profile.context.city_id]
    city = others[int(rng.integers(len(others)))]
    tree = {"id": "root", "label": "Today", "events": [], "children": [
        {"id": "job", "label": "Start a job", "children": [], "events": [
            {"id": "j", "template": "start_job", "start_month_offset": 0, "params": {"occupation_id": occupation}}]},
        {"id": "move", "label": "Move to another city", "children": [], "events": [
            {"id": "m", "template": "move", "start_month_offset": 2, "params": {"city_id": city}}]}]}
    request = {"schema_version": "1.0.0", "profile_id": pid, "horizon_months": 60, "n_paths": n_paths,
               "seed": seed, "tree": tree}
    return request, {"occupation": occupation, "city": city, "status": status}


def identity_residual(run, initial_cash: float) -> float:
    """Largest absolute cash-identity residual over all paths and months (CHF)."""
    previous = np.concatenate([np.full((run.n_paths, 1), initial_cash), run.cash[:, :-1]], axis=1)
    flows = run.inflow - run.outflow + run.unfunded - run.saving + run.interest
    return float(np.abs(run.cash - previous - flows).max())


def result_validator() -> Draft202012Validator:
    path = catalog.repo_root() / "contracts" / "scenario-result.schema.json"
    return Draft202012Validator(json.loads(path.read_text(encoding="utf-8")))


def run_trees(ids: list[str], n_paths: int) -> dict[str, Any]:
    """Run the standard tree for ``ids``; record exceptions, schema failures, NaN/inf, identity violations."""
    validator = result_validator()
    out: dict[str, Any] = {"n": len(ids), "n_paths": n_paths, "exceptions": [], "schema": [], "nan": [],
                           "identity": [], "max_residual": 0.0, "times": [], "status": Counter(),
                           "warning_codes": Counter(), "branch_status": Counter(), "choices": []}
    for pid in ids:
        try:
            profile = build_profile(pid, strict=False)
            request, choice = standard_request(profile, n_paths)
            out["choices"].append((pid, choice))
            out["status"][choice["status"]] += 1
            t0 = time.perf_counter()
            result = scenario_result(profile, request)
            out["times"].append(time.perf_counter() - t0)
            problems = [f"{'/'.join(map(str, e.path))}: {e.message[:80]}" for e in validator.iter_errors(result)]
            if problems:
                out["schema"].append((pid, problems[:2]))
            bad = non_finite(result)
            if bad:
                out["nan"].append((pid, bad[:2]))
            out["warning_codes"].update({w["code"] for w in result["warnings"]})
            for b in result["branches"]:
                out["branch_status"][b["status"]] += 1
            for o in run_request(request, profile).outcomes:
                res = identity_residual(o.run, profile.state.cash_chf)
                out["max_residual"] = max(out["max_residual"], res)
                finite = all(np.isfinite(a).all() for a in (o.run.cash, o.run.net_worth, o.run.debt))
                if res > IDENTITY_TOL or not finite:
                    out["identity"].append((pid, o.branch.branch_id, res, finite))
        except Exception as exc:
            out["exceptions"].append((pid, f"{type(exc).__name__}: {exc}", traceback.format_exc(limit=-3)))
    return out


# ---------------------------------------------------------------------------------------------
# report
# ---------------------------------------------------------------------------------------------

def _stats(times: list[float]) -> str:
    if not times:
        return "n/a"
    a = np.array(times)
    return f"mean {a.mean():.2f} s, median {np.median(a):.2f} s, max {a.max():.2f} s, total {a.sum():.0f} s"


def _failures(items: list, limit: int = 10) -> str:
    return "none" if not items else "\n".join(f"- `{i[0]}`: {i[1]}" for i in items[:limit])


def render(s1: dict[str, Any], s2: dict[str, Any]) -> str:
    p1 = not (s1["exceptions"] or s1["schema"] or s1["nan"])
    p2 = not (s2["exceptions"] or s2["schema"] or s2["nan"] or s2["identity"])
    verdict = "PASS" if p1 and p2 else "FAIL"
    summary = (
        f"**Verdict: {verdict}.** We built the profile of all {s1['n']:,} synthetic users and ran a standard "
        f"decision tree (do nothing / start a job / move to another city, 5 years, {s2['n_paths']} simulated "
        f"futures per branch) for {s2['n']} randomly drawn users. "
        f"Profiles: {len(s1['exceptions'])} errors, {len(s1['schema'])} schema violations, "
        f"{len(s1['nan'])} with NaN/inf. Scenario runs: {len(s2['exceptions'])} errors, "
        f"{len(s2['schema'])} invalid results, {len(s2['nan'])} with NaN/inf, "
        f"{len(s2['identity'])} violations of the cash-accounting identity (largest deviation "
        f"CHF {s2['max_residual']:.2e}). The pass rule of plan 06 §5 is zero in every one of these counts.")
    codes = md_table(["Warning code", "Profiles affected", "Occurrences"],
                     [(c, s1["warning_profiles"][c], s1["warning_codes"][c])
                      for c in sorted(s1["warning_codes"], key=lambda c: -s1["warning_profiles"][c])])
    counts = md_table(["Check", "Profiles (step 1)", "Scenario runs (step 2)"], [
        ("Users", s1["n"], s2["n"]), ("Exceptions", len(s1["exceptions"]), len(s2["exceptions"])),
        ("Schema failures", len(s1["schema"]), len(s2["schema"])), ("NaN / inf", len(s1["nan"]), len(s2["nan"])),
        ("Accounting-identity violations", "n/a", len(s2["identity"]))])
    return "\n".join([
        "# Generality run (plan 06 §5)", "", "## Summary", "", summary, "",
        "Generated by `python modelling/validation/generality.py` (deterministic: users drawn with seed "
        f"{DRAW_SEED}, request seed 0). Runtime figures below vary with the machine.", "",
        "## Pass / fail counts", "", counts, "",
        "## Step 1: profiles of all synthetic users", "",
        f"Runtime per profile: {_stats(s1['times'])}.", "",
        "Employment status of the users: " + ", ".join(f"{k} {v}" for k, v in sorted(s1["status"].items())) + ".",
        "", "Peer-group level used for the priors: "
        + ", ".join(f"{k} {v}" for k, v in sorted(s1["fallback"].items()))
        + " (`cell` = own status and age band, `status` = own status only, `all` = whole population).", "",
        "Complete months of history per profile: "
        + ", ".join(f"{k} months: {v}" for k, v in sorted(s1["months"].items())) + ".", "",
        "Warnings carried by the profiles:", "", codes if s1["warning_codes"] else "none", "",
        "Exceptions:", "", _failures(s1["exceptions"]), "", "Schema violations:", "", _failures(s1["schema"]), "",
        "NaN / inf:", "", _failures(s1["nan"]), "",
        "## Step 2: standard decision tree", "",
        f"{s2['n']} users drawn with seed {DRAW_SEED}; tree = baseline, `start_job` (own occupation if known, "
        "otherwise one matching the employment status; `graduate` for students) and `move` (to a random other "
        f"city of the 15 in the reference table); `n_paths` = {s2['n_paths']}, horizon 60 months. "
        "The full `ScenarioResult` (including breakdown and value of information) is computed and validated "
        "against `contracts/scenario-result.schema.json`; the cash identity "
        "`cash_t - cash_(t-1) = inflow - outflow + unfunded - saving + interest` is checked on every path and "
        "month of every branch.", "",
        f"Runtime per request (3 branches, full analysis): {_stats(s2['times'])}.", "",
        "Users by employment status: " + ", ".join(f"{k} {v}" for k, v in sorted(s2["status"].items())) + ".", "",
        "Branch status: " + ", ".join(f"{k} {v}" for k, v in sorted(s2["branch_status"].items())) + ".", "",
        "Warning codes in the results (number of requests): "
        + (", ".join(f"{k} {v}" for k, v in sorted(s2["warning_codes"].items())) or "none") + ".", "",
        "Exceptions:", "", _failures(s2["exceptions"]), "", "Invalid results:", "", _failures(s2["schema"]), "",
        "NaN / inf:", "", _failures(s2["nan"]), "", "Accounting-identity violations:", "",
        _failures([(p, f"{b}: residual {r:.3e}, finite={f}") for p, b, r, f in s2["identity"]]), ""])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--n-profiles", type=int, default=None, help="limit step 1 to the first N users (smoke test)")
    parser.add_argument("--n-users", type=int, default=100)
    parser.add_argument("--n-paths", type=int, default=500)
    parser.add_argument("--out", type=Path, default=REPORTS_DIR)
    args = parser.parse_args(argv)
    ids = list_profile_ids()
    t0 = time.perf_counter()
    s1 = run_profiles(ids[: args.n_profiles] if args.n_profiles else ids)
    print(f"step 1: {s1['n']} profiles in {time.perf_counter() - t0:.0f} s, {len(s1['exceptions'])} exceptions")
    t1 = time.perf_counter()
    s2 = run_trees(draw_users(ids, args.n_users), args.n_paths)
    print(f"step 2: {s2['n']} users in {time.perf_counter() - t1:.0f} s, {len(s2['exceptions'])} exceptions")
    path = write_report("generality.md", render(s1, s2), args.out)
    print(f"wrote {path}")
    failed = any(s1[k] for k in ("exceptions", "schema", "nan")) or any(
        s2[k] for k in ("exceptions", "schema", "nan", "identity"))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
