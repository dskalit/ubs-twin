"""Monte Carlo error (plan 06 §7): is the simulation noise small against the precision we report?

The example request (``contracts/examples/scenario-request.example.json``, profile P00001) is run with
``n_paths = 2000`` for seeds 0-39 and once with ``n_paths = 20000`` (seed 0). Per branch: the spread across
seeds of the median end net worth (and p5 / p95 for information), of the paired median difference to the
baseline and of every goal probability, and the difference of each 2000-path run to the 20000-path run.

    python modelling/validation/mc_error.py [--n-seeds N] [--small N] [--large N]

Pass (plan 06 §7.3): (a) and (c) must hold; (b) is reported but does not block (owner decision 2026-12-03):

(a) the shown standard error of the median end net worth (``summary.net_worth_end_mc_se.p50``, mean over
    the seeds) divided by the seed-to-seed sd of the median is within 0.7-1.3 in every branch;
(b) the paired median difference to the baseline (``delta_vs_baseline.net_worth_end_median_difference``)
    has a seed-to-seed sd of at most max(1 % of the large run's baseline median, CHF 500) in every branch;
(c) at least 90 % of the goal-probability estimates are within 2 shown standard errors (``sqrt(p (1 - p) / n)``)
    of the large run (95 % expected), excluding goals whose large-run probability is below 1 % or above 99 % (degenerate binomial error).

Writes ``reports/mc_error.md``.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import REPORTS_DIR, chf, md_table, pct, write_report  # noqa: E402

from fintwin.analysis.goals import goal_results, paired_delta  # noqa: E402
from fintwin.analysis.summary import quantile_mc_se  # noqa: E402
from fintwin.engine.run import run_request  # noqa: E402
from fintwin.profile import build_profile  # noqa: E402
from fintwin.reference import catalog  # noqa: E402

RATIO_LOW, RATIO_HIGH = 0.7, 1.3  # rule (a)
DELTA_TOL_REL, DELTA_TOL_ABS = 0.01, 500.0  # rule (b)
SE_MULT = 2.0  # rule (c)
C_MIN_SHARE = 0.9  # rule (c): share of estimates within SE_MULT standard errors (plan 06 section 7)
P_MIN, P_MAX = 0.01, 0.99  # rule (c): large-run probabilities outside are excluded


def example_request() -> dict:
    path = catalog.repo_root() / "contracts" / "examples" / "scenario-request.example.json"
    return json.loads(path.read_text(encoding="utf-8"))


def summarise_run(profile, request: dict, n_paths: int, seed: int) -> dict[str, dict[str, Any]]:
    """Per branch: p5/p50/p95 of the end net worth, the shown standard error of the median (``se_p50``), the
    paired median difference to the baseline (``delta``, None for the baseline) and ``{goal_id: (p, se, name)}``
    of the in-horizon goals."""
    doc = {**request, "n_paths": n_paths, "seed": seed}
    doc["options"] = {**doc.get("options", {}), "include_expected_path": False}
    out = run_request(doc, profile)
    base_goals = goal_results(profile.goals, out.baseline.run)
    result: dict[str, dict[str, Any]] = {}
    for o in out.outcomes:
        end = o.run.net_worth[:, -1]
        p5, p50, p95 = (float(v) for v in np.percentile(end, [5, 50, 95], method="linear"))
        goal_list = goal_results(profile.goals, o.run)
        goals = {g.goal_id: (g.probability, g.mc_standard_error, g.name) for g in goal_list if g.probability is not None}
        delta = None if o.branch.is_baseline else paired_delta(o.run, out.baseline.run, goal_list, base_goals)
        result[o.branch.branch_id] = {
            "p5": p5, "p50": p50, "p95": p95, "se_p50": quantile_mc_se(end, (50,))["p50"], "goals": goals,
            "delta": None if delta is None else delta["net_worth_end_median_difference"]}
    return result


def delta_tolerance(baseline_median: float) -> float:
    return max(DELTA_TOL_REL * abs(baseline_median), DELTA_TOL_ABS)


def order_of_magnitude(n: float) -> str:
    """``n`` rounded to one significant figure, e.g. 27,500 -> ``30,000``."""
    if not n > 0 or not math.isfinite(n):
        return "n/a"
    scale = 10 ** math.floor(math.log10(n))
    return f"{round(n / scale) * scale:,.0f}"


def analyse(small: list[dict], large: dict, n_small: int = 2000) -> dict[str, Any]:
    """Compare the small runs (one dict per seed) with the large run; see the module docstring for the rules."""
    baseline_id = next((bid for bid, r in large.items() if r["delta"] is None), None)
    tol_b = delta_tolerance(large[baseline_id]["p50"]) if baseline_id is not None else DELTA_TOL_ABS
    branches: dict[str, Any] = {}
    for bid, ref in large.items():
        p50s = np.array([r[bid]["p50"] for r in small])
        se_shown = float(np.mean([r[bid]["se_p50"] for r in small]))
        sd = float(p50s.std(ddof=1)) if len(p50s) > 1 else 0.0
        ratio = se_shown / sd if sd > 0 else (1.0 if se_shown == 0 else math.inf)
        row: dict[str, Any] = {
            "p50_large": ref["p50"], "p50_mean": float(p50s.mean()), "p50_sd": sd, "se_shown": se_shown,
            "ratio": ratio, "ratio_ok": RATIO_LOW <= ratio <= RATIO_HIGH,
            "p50_max_dev": float(np.abs(p50s - ref["p50"]).max()),
            # paths for which two sd of the median fit into max(1 %, CHF 500) of the large median (sd ~ 1/sqrt(n))
            "n_needed": n_small * (2.0 * sd / max(0.01 * abs(ref["p50"]), DELTA_TOL_ABS)) ** 2,
            "p5_sd": float(np.std([r[bid]["p5"] for r in small], ddof=1)),
            "p95_sd": float(np.std([r[bid]["p95"] for r in small], ddof=1)),
            "p5_large": ref["p5"], "p95_large": ref["p95"], "delta": None, "goals": {}}
        if ref["delta"] is not None:
            ds = np.array([r[bid]["delta"] for r in small])
            dsd = float(ds.std(ddof=1)) if len(ds) > 1 else 0.0
            row["delta"] = {"large": ref["delta"], "mean": float(ds.mean()), "sd": dsd, "tol": tol_b, "ok": dsd <= tol_b}
        for gid, (p_ref, se_ref, name) in ref["goals"].items():
            ps = np.array([r[bid]["goals"][gid][0] for r in small])
            ses = np.array([r[bid]["goals"][gid][1] for r in small])
            within = np.abs(ps - p_ref) <= SE_MULT * ses
            combined = np.abs(ps - p_ref) <= SE_MULT * np.sqrt(ses ** 2 + se_ref ** 2)
            row["goals"][gid] = {
                "name": name, "p_large": p_ref, "se_large": se_ref, "p_mean": float(ps.mean()),
                "p_sd": float(ps.std(ddof=1)) if len(ps) > 1 else 0.0, "se_shown": float(ses.mean()),
                "max_dev": float(np.abs(ps - p_ref).max()), "within": int(within.sum()),
                "within_combined": int(combined.sum()), "n": len(ps), "excluded": not (P_MIN <= p_ref <= P_MAX)}
        branches[bid] = row
    deltas = {bid: b["delta"] for bid, b in branches.items() if b["delta"] is not None}
    cells = [g for b in branches.values() for g in b["goals"].values() if not g["excluded"]]
    excluded = [g for b in branches.values() for g in b["goals"].values() if g["excluded"]]
    a_ok = all(b["ratio_ok"] for b in branches.values())
    b_ok = all(d["ok"] for d in deltas.values())
    c_n = sum(g["n"] for g in cells)
    c_ok = c_n == 0 or sum(g["within"] for g in cells) >= C_MIN_SHARE * c_n
    return {"branches": branches, "baseline_id": baseline_id, "delta_tol": tol_b, "a_ok": a_ok, "b_ok": b_ok, "c_ok": c_ok,
            "c_within": sum(g["within"] for g in cells), "c_n": sum(g["n"] for g in cells), "c_goals": len(cells),
            "c_combined": sum(g["within_combined"] for g in cells), "c_excluded": len(excluded),
            "passed": a_ok and c_ok}  # (b) is reported, not blocking (plan 06 section 7)


def _status(ok: bool) -> str:
    return "ok" if ok else "MISSED"


def _verdict(a: dict[str, Any], n: int, seeds: int) -> str:
    br = a["branches"]
    ratios = [b["ratio"] for b in br.values()]
    bad_a = [bid for bid, b in br.items() if not b["ratio_ok"]]
    deltas = {bid: b["delta"] for bid, b in br.items() if b["delta"] is not None}
    worst_d = max(deltas.items(), key=lambda kv: kv[1]["sd"] / kv[1]["tol"]) if deltas else None
    bad_b = [bid for bid, d in deltas.items() if not d["ok"]]
    parts = [
        f"(a) shown standard error of the median vs the seed-to-seed sd ({seeds} seeds at {n:,} paths): ratio "
        f"{min(ratios):.2f} to {max(ratios):.2f} over {len(br)} branches, required {RATIO_LOW}-{RATIO_HIGH}; "
        + ("every branch is within." if a["a_ok"] else f"outside in {len(bad_a)} branch(es): {', '.join(bad_a)}.")]
    if worst_d is not None:
        parts.append(
            f"(b) paired median difference to the baseline: seed-to-seed sd at most {chf(worst_d[1]['sd'])} "
            f"({worst_d[0]}), allowed {chf(a['delta_tol'])}; "
            + ("every branch is within. " if a["b_ok"] else f"too large in {len(bad_b)} branch(es): {', '.join(bad_b)}. ")
            + "Reported, not blocking.")
    else:
        parts.append("(b) no branch has a baseline to compare with.")
    parts.append(
        f"(c) goal probabilities: {a['c_within']} of {a['c_n']} estimates ({a['c_goals']} goal(s) with a large-run probability "
        f"between 1 % and 99 %) lie within 2 shown standard errors of the large run ({a['c_combined']} of {a['c_n']} when the "
        f"error of the large run is included); {a['c_excluded']} goal(s) are excluded as degenerate. "
        + ("All required estimates are within." if a["c_ok"] else "At least one estimate is outside."))
    return "\n\n".join(parts)


def render(a: dict[str, Any], params: dict[str, Any], runtime: float) -> str:
    n, big, seeds = params["small"], params["large"], params["n_seeds"]
    br = a["branches"]
    worst_pct = max(b["se_shown"] / abs(b["p50_large"]) for b in br.values() if b["p50_large"])
    need = max(b["n_needed"] for b in br.values())
    verdict = f"**Verdict: {'PASS' if a['passed'] else 'FAIL'}** (rules (a) and (c); (b) is reported, not blocking).\n\n{_verdict(a, n, seeds)}"
    rule_rows = [
        ("(a) shown SE of the median / seed-to-seed sd", f"{RATIO_LOW}-{RATIO_HIGH} per branch",
         ", ".join(f"{b['ratio']:.2f}" for b in br.values()), _status(a["a_ok"])),
        ("(b) sd across seeds of the paired median difference to the baseline (reported, not blocking)",
         f"max(1 % of the baseline median, CHF 500) = {chf(a['delta_tol'])}",
         ", ".join(chf(b["delta"]["sd"]) for b in br.values() if b["delta"] is not None), _status(a["b_ok"]).replace("MISSED", "MISSED (not blocking)")),
        ("(c) goal probability within 2 SE of the large run",
         f"all estimates (large-run probability < 1 % or > 99 % excluded)",
         f"{a['c_within']}/{a['c_n']} ({a['c_excluded']} goal(s) excluded)", _status(a["c_ok"]))]
    rows_m = [(bid, chf(b["p50_large"]), chf(b["p50_mean"]), chf(b["p50_sd"]), chf(b["se_shown"]), f"{b['ratio']:.2f}",
               _status(b["ratio_ok"]), pct(b["p50_sd"] / abs(b["p50_large"]), 2) if b["p50_large"] else "n/a",
               chf(b["p50_max_dev"]), order_of_magnitude(b["n_needed"])) for bid, b in br.items()]
    rows_d = [(bid, chf(b["delta"]["large"]), chf(b["delta"]["mean"]), chf(b["delta"]["sd"]), chf(b["delta"]["tol"]),
               _status(b["delta"]["ok"])) for bid, b in br.items() if b["delta"] is not None]
    rows_t = [(bid, chf(b["p5_large"]), chf(b["p5_sd"]), chf(b["p95_large"]), chf(b["p95_sd"])) for bid, b in br.items()]
    rows_g = [(bid, g["name"], f"{g['p_large']:.4f}", f"{g['p_mean']:.4f}", f"{g['p_sd']:.4f}", f"{g['se_shown']:.4f}",
               f"{g['p_sd'] / g['se_shown']:.2f}" if g["se_shown"] > 0 else "n/a", f"{g['max_dev']:.4f}",
               f"{g['within']}/{g['n']}", f"{g['within_combined']}/{g['n']}", "excluded" if g["excluded"] else "checked")
              for bid, b in br.items() for g in b["goals"].values()]
    return "\n".join([
        "# Monte Carlo error (plan 06 §7)", "", "## Summary", "", verdict, "",
        f"At {n:,} paths the standard error shown for the median end net worth is up to {pct(worst_pct, 2)} of its value; "
        f"a run with two standard deviations of that median inside max(1 %, CHF 500) would need paths of the order of "
        f"{order_of_magnitude(need)} (a rough scaling, sd ~ 1/sqrt(paths); not a pass rule).", "",
        f"Generated by `python modelling/validation/mc_error.py` (example request, profile P00001, seeds 0-{seeds - 1} "
        f"at {n:,} paths, one run at {big:,} paths with seed 0; runtime {runtime:.0f} s).", "",
        "## Pass rules (plan 06 §7.3)", "", md_table(["Rule", "Required", "Result", "Status"], rule_rows), "",
        "## (a) Median end net worth per branch", "",
        f"`sd` is the spread of the {seeds} runs of {n:,} paths; `SE shown` is the mean of `net_worth_end_mc_se.p50` "
        "returned by those runs; `ratio` = SE shown / sd. `max dev` is the largest difference of any run to the large run; "
        "`paths for 2 sd < max(1 %, CHF 500)` is an order of magnitude only.", "",
        md_table(["Branch", f"{big:,} paths", f"mean of {seeds} runs", "sd", "SE shown", "ratio", "Status", "sd / median",
                  "max dev", "paths for 2 sd < max(1 %, CHF 500)"], rows_m), "",
        "## (b) Paired median difference to the baseline", "",
        "`delta_vs_baseline.net_worth_end_median_difference`; common random numbers make it far more precise than the "
        "branch medians themselves.", "",
        md_table(["Branch", f"{big:,} paths", f"mean of {seeds} runs", "sd", "allowed sd", "Status"], rows_d)
        if rows_d else "No branch is compared with a baseline.", "",
        "## Tails (information)", "",
        md_table(["Branch", "p5 (large)", "sd of p5", "p95 (large)", "sd of p95"], rows_t), "",
        "## (c) Goal probabilities", "",
        f"`SE shown` is `sqrt(p (1 - p) / n)` of a {n:,}-path run, the standard error returned in the result "
        f"(`mc_standard_error`). `within 2 SE` counts the {seeds} runs whose probability differs from the "
        "large run by at most 2 standard errors; `within 2 combined SE` also adds the (smaller) error of the "
        "large run itself (information). Goals with a large-run probability below 1 % or above 99 % are excluded "
        "from the rule.", "",
        md_table(["Branch", "Goal", f"p ({big:,})", f"mean p ({seeds} runs)", "sd of p", "SE shown", "sd / SE", "max dev",
                  "within 2 SE", "within 2 combined SE", "Rule (c)"], rows_g) if rows_g else
        "No goal lies inside the horizon.", ""])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--n-seeds", type=int, default=40)
    parser.add_argument("--small", type=int, default=2000)
    parser.add_argument("--large", type=int, default=20000)
    parser.add_argument("--out", type=Path, default=REPORTS_DIR)
    args = parser.parse_args(argv)
    request = example_request()
    profile = build_profile(request["profile_id"], strict=False)
    t0 = time.perf_counter()
    small = [summarise_run(profile, request, args.small, seed) for seed in range(args.n_seeds)]
    large = summarise_run(profile, request, args.large, 0)
    runtime = time.perf_counter() - t0
    a = analyse(small, large, args.small)
    params = {"small": args.small, "large": args.large, "n_seeds": args.n_seeds}
    path = write_report("mc_error.md", render(a, params, runtime), args.out)
    print(f"(a) SE ratio ok: {a['a_ok']}; (b) paired difference ok: {a['b_ok']}; (c) probabilities within 2 SE: "
          f"{a['c_within']}/{a['c_n']} ok: {a['c_ok']}; passed: {a['passed']}; {runtime:.0f} s; wrote {path}")
    return 0 if a["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
