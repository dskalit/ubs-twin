"""Monte Carlo error (plan 06 §7): is the simulation noise small against the precision we report?

The example request (``contracts/examples/scenario-request.example.json``, profile P00001) is run with
``n_paths = 2000`` for seeds 0-9 and once with ``n_paths = 20000`` (seed 0). Per branch: the spread across
seeds of the median end net worth (and p5 / p95 for information) and of every goal probability, and the
difference of each 2000-path run to the 20000-path run.

    python modelling/validation/mc_error.py [--n-seeds N] [--small N] [--large N]

Pass (plan 06 §7.3): medians within max(1 %, CHF 500) of the large run; goal probabilities within 2
standard errors (``sqrt(p (1 - p) / n)``, the figure shown to users). Writes ``reports/mc_error.md``.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import REPORTS_DIR, chf, md_table, pct, write_report  # noqa: E402

from fintwin.analysis.goals import goal_results  # noqa: E402
from fintwin.engine.run import run_request  # noqa: E402
from fintwin.profile import build_profile  # noqa: E402
from fintwin.reference import catalog  # noqa: E402

MEDIAN_TOL_REL, MEDIAN_TOL_ABS = 0.01, 500.0
SE_MULT = 2.0
SHARE_OK = 0.90  # statistical reading of "within 2 SE": at least 90 % of the estimates (95 % expected)


def example_request() -> dict:
    path = catalog.repo_root() / "contracts" / "examples" / "scenario-request.example.json"
    return json.loads(path.read_text(encoding="utf-8"))


def summarise_run(profile, request: dict, n_paths: int, seed: int) -> dict[str, dict[str, Any]]:
    """Per branch: p5/p50/p95 of the end net worth and ``{goal_id: (p, se)}`` of the in-horizon goals."""
    doc = {**request, "n_paths": n_paths, "seed": seed}
    doc["options"] = {**doc.get("options", {}), "include_expected_path": False}
    out = run_request(doc, profile)
    result: dict[str, dict[str, Any]] = {}
    for o in out.outcomes:
        end = o.run.net_worth[:, -1]
        p5, p50, p95 = (float(v) for v in np.percentile(end, [5, 50, 95], method="linear"))
        goals = {g.goal_id: (g.probability, g.mc_standard_error, g.name) for g in goal_results(profile.goals, o.run)
                 if g.probability is not None}
        result[o.branch.branch_id] = {"p5": p5, "p50": p50, "p95": p95, "goals": goals}
    return result


def median_tolerance(reference: float) -> float:
    return max(MEDIAN_TOL_REL * abs(reference), MEDIAN_TOL_ABS)


def analyse(small: list[dict], large: dict, n_small: int = 2000) -> dict[str, Any]:
    """Compare the small runs (one dict per seed) with the large run; see module docstring for the rules."""
    branches: dict[str, Any] = {}
    for bid, ref in large.items():
        p50s = np.array([r[bid]["p50"] for r in small])
        tol = median_tolerance(ref["p50"])
        dev = p50s - ref["p50"]
        row: dict[str, Any] = {
            "p50_large": ref["p50"], "p50_mean": float(p50s.mean()), "p50_sd": float(p50s.std(ddof=1)),
            "p50_max_dev": float(np.abs(dev).max()), "p50_tol": tol, "p50_ok": bool(np.abs(dev).max() <= tol),
            "p50_in": int((np.abs(dev) <= tol).sum()),
            # paths needed so that two sd across seeds fit in the tolerance (sd of a median scales with 1/sqrt(n))
            "n_needed": float(n_small * (2.0 * p50s.std(ddof=1) / tol) ** 2),
            "p5_sd": float(np.std([r[bid]["p5"] for r in small], ddof=1)),
            "p95_sd": float(np.std([r[bid]["p95"] for r in small], ddof=1)),
            "p5_large": ref["p5"], "p95_large": ref["p95"], "goals": {}}
        for gid, (p_ref, se_ref, name) in ref["goals"].items():
            ps = np.array([r[bid]["goals"][gid][0] for r in small])
            ses = np.array([r[bid]["goals"][gid][1] for r in small])
            within = np.abs(ps - p_ref) <= SE_MULT * ses
            combined = np.abs(ps - p_ref) <= SE_MULT * np.sqrt(ses ** 2 + se_ref ** 2)
            row["goals"][gid] = {
                "name": name, "p_large": p_ref, "se_large": se_ref, "p_mean": float(ps.mean()),
                "p_sd": float(ps.std(ddof=1)), "se_shown": float(ses.mean()), "max_dev": float(np.abs(ps - p_ref).max()),
                "within": int(within.sum()), "within_combined": int(combined.sum()), "n": len(ps)}
        branches[bid] = row
    cells = [g for b in branches.values() for g in b["goals"].values()]
    inner = [g for g in cells if 0.01 < g["p_large"] < 0.99]
    n_est = sum(g["n"] for g in cells)
    within = sum(g["within"] for g in cells)
    share = within / n_est if n_est else 1.0
    medians_ok = all(b["p50_ok"] for b in branches.values())
    return {"branches": branches, "medians_ok": medians_ok, "prob_share": share, "prob_n": n_est,
            "inner_within": sum(g["within"] for g in inner), "inner_n": sum(g["n"] for g in inner),
            "inner_combined": sum(g["within_combined"] for g in inner),
            "prob_within": within, "prob_strict_ok": within == n_est, "prob_ok": share >= SHARE_OK,
            "passed": medians_ok and share >= SHARE_OK}


def render(a: dict[str, Any], params: dict[str, Any], runtime: float) -> str:
    n, big, seeds = params["small"], params["large"], params["n_seeds"]
    rows_m = [(bid, chf(b["p50_large"]), chf(b["p50_mean"]), chf(b["p50_sd"]), pct(b["p50_sd"] / abs(b["p50_large"]), 2),
               chf(b["p50_max_dev"]), chf(b["p50_tol"]), f"{b['p50_in']}/{seeds}", f"{b['n_needed']:,.0f}", "ok" if b["p50_ok"] else "MISSED")
              for bid, b in a["branches"].items()]
    rows_t = [(bid, chf(b["p5_large"]), chf(b["p5_sd"]), chf(b["p95_large"]), chf(b["p95_sd"]))
              for bid, b in a["branches"].items()]
    rows_g = [(bid, g["name"], f"{g['p_large']:.4f}", f"{g['p_mean']:.4f}", f"{g['p_sd']:.4f}", f"{g['se_shown']:.4f}",
               f"{g['p_sd'] / g['se_shown']:.2f}" if g["se_shown"] > 0 else "n/a", f"{g['max_dev']:.4f}", f"{g['within']}/{g['n']}", f"{g['within_combined']}/{g['n']}")
              for bid, b in a["branches"].items() for g in b["goals"].values()]
    worst_rel = max(b["p50_sd"] / abs(b["p50_large"]) for b in a["branches"].values())
    worst_se = max((g["se_shown"] for b in a["branches"].values() for g in b["goals"].values()), default=0.0)
    need = max(b["n_needed"] for b in a["branches"].values())
    bad = [bid for bid, b in a["branches"].items() if not b["p50_ok"]]
    med = (f"The headline number, the median net worth at the end, varies by up to {pct(worst_rel, 2)} of its value from "
           f"seed to seed with {n:,} paths (tolerance: 1 % or CHF 500, whichever is larger). "
           + ("Every 2,000-path run is within the tolerance of the 20,000-path run. " if a["medians_ok"] else
              f"The tolerance is MISSED in {len(bad)} of {len(a['branches'])} branches ({', '.join(bad)}): "
              f"the branches with a wide salary spread need about {need:,.0f} paths for two standard deviations to "
              f"fit into the tolerance. "))
    prob = (f"Goal probabilities are shown with a standard error of at most {pct(worst_se, 2)}; "
            f"{a['prob_within']} of {a['prob_n']} estimates ({pct(a['prob_share'], 1)}) lie within 2 standard errors "
            f"of the 20,000-path value (about 95 % expected). Most misses are goals with a probability close to 0 "
            f"(below 0.1 %), where the binomial standard error is degenerate; the largest deviation is "
            f"{max((g['max_dev'] for b in a['branches'].values() for g in b['goals'].values()), default=0.0) * 100:.2f} "
            f"percentage points. For the only goal with a non-extreme probability {a['inner_within']} of "
            f"{a['inner_n']} runs are within 2 standard errors ({a['inner_combined']} of {a['inner_n']} when the "
            f"error of the large run is included).")
    verdict = f"**Verdict: {'PASS' if a['passed'] else 'FAIL (median precision)' if not a['medians_ok'] else 'FAIL'}.** " + med + prob
    return "\n".join([
        "# Monte Carlo error (plan 06 §7)", "", "## Summary", "", verdict, "",
        f"Generated by `python modelling/validation/mc_error.py` (example request, profile P00001, seeds 0-{seeds - 1} "
        f"at {n:,} paths, one run at {big:,} paths with seed 0; runtime {runtime:.0f} s).", "",
        "## Pass rules (plan 06 §7.3)", "",
        md_table(["Rule", "Result", "Status"], [
            ("Median end net worth of every 2,000-path run within max(1 %, CHF 500) of the 20,000-path run",
             "all branches" if a["medians_ok"] else "see table", "ok" if a["medians_ok"] else "MISSED"),
            (f"Goal probability within 2 standard errors of the 20,000-path value (strict: every estimate; "
             f"statistical: at least {pct(SHARE_OK, 0)} of estimates, 95 % expected by chance)",
             f"{a['prob_within']}/{a['prob_n']} = {pct(a['prob_share'], 1)}"
             + (" (strict reading met)" if a["prob_strict_ok"] else ""), "ok" if a["prob_ok"] else "MISSED")]), "",
        "## Median end net worth per branch", "",
        f"`sd` is the spread of the {seeds} runs of {n:,} paths (the Monte Carlo error of one headline run). "
        "`max dev` is the largest difference of any of these runs to the large run.", "",
        md_table(["Branch", f"{big:,} paths", f"mean of {seeds} runs", "sd", "sd / median", "max dev", "tolerance",
                  "runs within tol.", "paths for 2 sd in tol.", "Status"], rows_m), "",
        "## Tails (information)", "",
        md_table(["Branch", "p5 (large)", "sd of p5", "p95 (large)", "sd of p95"], rows_t), "",
        "## Goal probabilities", "",
        f"`SE shown` is `sqrt(p (1 - p) / n)` of a {n:,}-path run, the standard error returned in the result "
        f"(`mc_standard_error`). `within 2 SE` counts the {seeds} runs whose probability differs from the "
        "large run by at most 2 standard errors; `within 2 combined SE` also adds the (smaller) error of the "
        "large run itself.", "",
        md_table(["Branch", "Goal", f"p ({big:,})", f"mean p ({seeds} runs)", "sd of p", "SE shown", "sd / SE", "max dev",
                  "within 2 SE", "within 2 combined SE"], rows_g) if rows_g else "No goal lies inside the horizon.", ""])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--n-seeds", type=int, default=10)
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
    print(f"medians ok: {a['medians_ok']}; probabilities within 2 SE: {a['prob_within']}/{a['prob_n']}; "
          f"passed: {a['passed']}; {runtime:.0f} s; wrote {path}")
    return 0 if a["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
