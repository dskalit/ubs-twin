"""Calibration backtest (plan 06 §6): are the Bayesian intervals honest?

For 200 users drawn with seed 0: peer priors are built leave-one-out from months 1-12 of all other users,
the profile from months 1-12 of the user, and the baseline is simulated for months 13-24 in ledger mode
(plan 03 §7.9) from the observed closing cash of month 12. The observed closing cash of month 24 is
compared with the simulated distribution: coverage of the central 50 % and 90 % intervals, probability
integral transform (PIT) values and their 10-bin histogram.

    python modelling/validation/calibration.py [--n-users N] [--n-paths N]

Writes ``reports/calibration.md`` and ``reports/calibration_pit.svg`` (matplotlib is not a dependency, so
the histogram is a markdown table and a hand-written SVG instead of a PNG). The script only measures: if a
target is missed it reports the numbers and suspected causes; nothing is tuned.
"""

from __future__ import annotations

import argparse
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import REPORTS_DIR, md_table, pct, write_report  # noqa: E402

from fintwin.engine.request import enumerate_branches, parse_request  # noqa: E402
from fintwin.engine.simulate import simulate_branch  # noqa: E402
from fintwin.engine.timeline import compile_branch  # noqa: E402
from fintwin.profile import build_profile, list_profile_ids, priors  # noqa: E402
from fintwin.profile.ingest import ProfileInputs, load_dataset  # noqa: E402
from fintwin.profile.monthly import prepare_ledger  # noqa: E402
from fintwin.profile.priors import build_peer_priors, priors_config  # noqa: E402
from fintwin.rng import named_stream  # noqa: E402

DRAW_SEED = 0
N_BINS = 10
TARGETS = {"cov90": (0.85, 0.95), "cov50": (0.42, 0.58), "mean_pit": (0.45, 0.55)}
PROTOTYPE = {"cov90": 0.96, "mean_pit": 0.59}  # plan 06 §6: the frozen prototype in twin/


# ---------------------------------------------------------------------------------------------
# set-up
# ---------------------------------------------------------------------------------------------

def install_peer_cache() -> None:
    """Memoise the per-profile feature extraction behind ``build_peer_priors``.

    Building the priors of one leave-one-out population re-reads all 1,200 ledgers (9 s); the features of a
    peer do not depend on who is excluded, so they are computed once. Pure memoisation: the priors are the
    same as without the cache.
    """
    if getattr(priors, "_validation_cache", None) is not None:
        return
    original = priors._peer
    cache: dict[tuple, Any] = {}

    def cached(profile_id, history_end_month, data_path):
        key = (profile_id, history_end_month, str(data_path))
        if key not in cache:
            cache[key] = original(profile_id, history_end_month, data_path)
        return cache[key]

    priors._peer = cached
    priors._validation_cache = cache


def draw_users(ids: list[str], n: int, seed: int = DRAW_SEED) -> list[str]:
    rng = named_stream(seed, "validation.calibration.users")
    pick = rng.choice(len(ids), size=min(n, len(ids)), replace=False)
    return [ids[i] for i in sorted(pick)]


def history_and_target_months() -> tuple[str, str]:
    """Month 12 (last month of the history) and month 24 (the month compared), from the cash table."""
    months = sorted(next(iter(load_dataset().records.values())).cash_by_month)
    return months[11], months[23]


def pit_value(sim: np.ndarray, observed: float) -> float:
    """Probability integral transform of ``observed`` under the empirical distribution of ``sim``
    (mid-rank for ties)."""
    below, equal = float((sim < observed).sum()), float((sim == observed).sum())
    return (below + 0.5 * equal) / sim.size


def observed_category_totals(profile_id: str, months: list[str]) -> dict[str, float]:
    """Observed annual total per model category over ``months`` (positive amounts, as the profile uses)."""
    inputs = ProfileInputs.from_dataset(profile_id)
    cfg = priors_config()["complete_month"]
    monthly = prepare_ledger(inputs.transactions, inputs.as_of_date, None, cfg["first_day_max"],
                             cfg["last_day_min"]).monthly
    pos = [monthly.months.index(m) for m in months]
    return {c: float(v[pos].sum()) for c, v in monthly.values.items()}


# ---------------------------------------------------------------------------------------------
# one user
# ---------------------------------------------------------------------------------------------

def backtest_user(profile_id: str, m12: str, m24: str, n_paths: int, seed: int = 0) -> dict[str, Any]:
    """Backtest of one user (see module docstring). Raises if any month after ``m12`` could leak."""
    record = load_dataset().records[profile_id]
    pp = build_peer_priors(history_end_month=m12, exclude=[profile_id])
    assert pp.meta["excluded"] == [profile_id] and pp.meta["history_end_month"] == m12
    profile = build_profile(profile_id, history_end_month=m12, peer_priors=pp)
    assert profile.as_of_month == m12, f"profile ends in {profile.as_of_month}, expected {m12}"
    assert profile.history.last_month == m12
    assert abs(profile.state.cash_chf - record.cash_by_month[m12]) < 1e-6
    doc = {"schema_version": "1.0.0", "profile_id": profile_id, "horizon_months": 12, "n_paths": n_paths,
           "seed": seed, "tree": {"id": "root", "label": "Today", "events": [], "children": []}}
    request = parse_request(doc, profile)
    branch = enumerate_branches(request)[0]
    run = simulate_branch(profile, compile_branch(profile, branch, request), request, mode="ledger")
    assert run.months[-1] == m24
    final = run.cash[:, -1]
    observed = record.cash_by_month[m24]
    q05, q25, q75, q95 = np.percentile(final, [5, 25, 75, 95])
    sd = float(final.std(ddof=1))
    sign = {m.item_id: (1.0 if m.direction == "in" else -1.0) for m in run.item_meta}
    sim_items = {i: sign[i] * float(run.item_means[k].sum()) for k, i in enumerate(run.item_ids)
                 if i in run.timeline.items}
    observed_totals = observed_category_totals(profile_id, list(run.months))
    obs_items = {c: sign.get(c, 1.0 if c == "other_income" else -1.0) * v for c, v in observed_totals.items()}
    return {
        "profile_id": profile_id, "status": profile.context.employment.status, "start": profile.state.cash_chf,
        "observed": observed, "sim_mean": float(final.mean()), "sim_median": float(np.median(final)),
        "sim_sd": sd, "q05": float(q05), "q25": float(q25), "q75": float(q75), "q95": float(q95),
        "pit": pit_value(final, observed), "in50": bool(q25 <= observed <= q75), "in90": bool(q05 <= observed <= q95),
        "z": (observed - float(final.mean())) / sd if sd > 0 else float("nan"),
        "sim_items": sim_items, "obs_items": obs_items, "warnings": sorted({c for c, _ in run.warnings}),
    }


def run_backtest(ids: list[str], m12: str, m24: str, n_paths: int) -> tuple[list[dict], list[tuple[str, str]]]:
    rows, failures = [], []
    for pid in ids:
        try:
            rows.append(backtest_user(pid, m12, m24, n_paths))
        except Exception as exc:
            failures.append((pid, f"{type(exc).__name__}: {exc}"))
    return rows, failures


# ---------------------------------------------------------------------------------------------
# aggregation
# ---------------------------------------------------------------------------------------------

def pit_histogram(pits: np.ndarray, bins: int = N_BINS) -> np.ndarray:
    return np.histogram(pits, bins=bins, range=(0.0, 1.0))[0]


def summarise(rows: list[dict]) -> dict[str, Any]:
    pits = np.array([r["pit"] for r in rows])
    n = len(rows)
    cov50 = float(np.mean([r["in50"] for r in rows]))
    cov90 = float(np.mean([r["in90"] for r in rows]))
    z = np.array([r["z"] for r in rows])
    z = z[np.isfinite(z)]
    hist = pit_histogram(pits)
    expected = n / N_BINS
    chi2 = float(((hist - expected) ** 2 / expected).sum())
    return {
        "n": n, "cov50": cov50, "cov90": cov90, "mean_pit": float(pits.mean()), "median_pit": float(np.median(pits)),
        "se50": float(np.sqrt(0.5 * 0.5 / n)), "se90": float(np.sqrt(0.9 * 0.1 / n)),
        "se_pit": float(np.sqrt(1 / 12 / n)), "hist": hist, "chi2": chi2,
        "below90": float(np.mean([r["observed"] < r["q05"] for r in rows])),
        "above90": float(np.mean([r["observed"] > r["q95"] for r in rows])),
        "z_mean": float(z.mean()), "z_sd": float(z.std(ddof=1)),
        "bias_median": float(np.median([r["observed"] - r["sim_median"] for r in rows])),
        "bias_mean": float(np.mean([r["observed"] - r["sim_mean"] for r in rows])),
        "sd_sim_median": float(np.median([r["sim_sd"] for r in rows])),
        "sd_err": float(np.std([r["observed"] - r["sim_mean"] for r in rows], ddof=1)),
        "ok": {"cov90": TARGETS["cov90"][0] <= cov90 <= TARGETS["cov90"][1],
               "cov50": TARGETS["cov50"][0] <= cov50 <= TARGETS["cov50"][1],
               "mean_pit": TARGETS["mean_pit"][0] <= float(pits.mean()) <= TARGETS["mean_pit"][1]},
    }


def by_status(rows: list[dict]) -> list[tuple]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        groups[r["status"]].append(r)
    out = []
    for status, g in sorted(groups.items()):
        out.append((status, len(g), pct(np.mean([r["in50"] for r in g]), 0), pct(np.mean([r["in90"] for r in g]), 0),
                    f"{np.mean([r['pit'] for r in g]):.2f}", f"{np.mean([r['z'] for r in g]):+.2f}"))
    return out


def category_bias(rows: list[dict]) -> list[tuple]:
    """Mean over users of simulated vs observed signed annual total per category, largest gap first."""
    cats = sorted({c for r in rows for c in (*r["sim_items"], *r["obs_items"])})
    table = []
    for c in cats:
        sim = np.array([r["sim_items"].get(c, 0.0) for r in rows])
        obs = np.array([r["obs_items"].get(c, 0.0) for r in rows])
        table.append((c, float(sim.mean()), float(obs.mean()), float((obs - sim).mean())))
    table = [t for t in table if abs(t[1]) >= 0.5 or abs(t[2]) >= 0.5]
    table.sort(key=lambda t: -abs(t[3]))
    sim_total = np.array([sum(r["sim_items"].values()) for r in rows])
    obs_total = np.array([sum(r["obs_items"].values()) for r in rows])
    actual = np.array([r["observed"] - r["start"] for r in rows])
    sim_cash = np.array([r["sim_mean"] - r["start"] for r in rows])
    table.append(("**Sum of all categories**", float(sim_total.mean()), float(obs_total.mean()),
                  float((obs_total - sim_total).mean())))
    table.append(("**Actual change of the cash balance**", float(sim_cash.mean()), float(actual.mean()),
                  float((actual - sim_cash).mean())))
    return table


# ---------------------------------------------------------------------------------------------
# report
# ---------------------------------------------------------------------------------------------

def pit_svg(hist: np.ndarray) -> str:
    n = int(hist.sum())
    w, h, left, bottom, top = 520, 300, 50, 40, 30
    plot_w, plot_h = w - left - 20, h - bottom - top
    ymax = max(float(hist.max()), 2.0 * n / N_BINS) * 1.1
    bar = plot_w / N_BINS
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
             'font-family="sans-serif" font-size="11">',
             f'<text x="{left}" y="18" font-size="13" font-weight="bold">PIT histogram of the closing cash of month 24 '
             f'(n = {n})</text>']
    for k, c in enumerate(hist):
        bh = plot_h * float(c) / ymax
        x, y = left + k * bar, top + plot_h - bh
        parts.append(f'<rect x="{x + 1:.1f}" y="{y:.1f}" width="{bar - 2:.1f}" height="{bh:.1f}" fill="#4878a8"/>')
        parts.append(f'<text x="{x + bar / 2:.1f}" y="{y - 3:.1f}" text-anchor="middle">{int(c)}</text>')
        parts.append(f'<text x="{x + bar / 2:.1f}" y="{h - bottom + 14}" text-anchor="middle">{k / N_BINS:.1f}-{(k + 1) / N_BINS:.1f}</text>')
    ey = top + plot_h - plot_h * (n / N_BINS) / ymax
    parts.append(f'<line x1="{left}" x2="{left + plot_w}" y1="{ey:.1f}" y2="{ey:.1f}" stroke="#c0392b" stroke-dasharray="5,3"/>')
    parts.append(f'<text x="{left + plot_w}" y="{ey - 4:.1f}" text-anchor="end" fill="#c0392b">uniform = perfectly calibrated '
                 f'({n / N_BINS:.0f} per bin)</text>')
    parts.append(f'<line x1="{left}" x2="{left + plot_w}" y1="{top + plot_h}" y2="{top + plot_h}" stroke="#333"/>')
    parts.append(f'<text x="{left + plot_w / 2}" y="{h - 6}" text-anchor="middle">PIT value (share of simulated futures below the observed value)</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def verdict_text(s: dict[str, Any]) -> str:
    met = all(s["ok"].values())
    head = (f"**Verdict: {'TARGET MET' if met else 'TARGET MISSED'}.** For {s['n']} users we pretended it was the end "
            "of month 12, built the twin from months 1-12 only (the priors from all other users), simulated the next "
            "12 months and compared the predicted range of the cash balance with what the data later shows. ")
    nums = (f"The 90 % interval contained the true value in {pct(s['cov90'])} of cases (target 85-95 %), the 50 % "
            f"interval in {pct(s['cov50'])} (target 42-58 %); the average position of the truth inside the "
            f"predicted distribution (mean PIT, 0.50 = centred) is {s['mean_pit']:.2f} (target 0.45-0.55). ")
    if met:
        tail = "The intervals are honest: not systematically too wide, too narrow, optimistic or pessimistic."
    else:
        wide = s["cov90"] > TARGETS["cov90"][1] or s["cov50"] > TARGETS["cov50"][1]
        narrow = s["cov90"] < TARGETS["cov90"][0] or s["cov50"] < TARGETS["cov50"][0]
        bits = []
        if wide:
            bits.append("the intervals are too wide (the twin is more uncertain than it needs to be)")
        if narrow:
            bits.append("the intervals are too narrow (the twin is overconfident)")
        if s["mean_pit"] > TARGETS["mean_pit"][1]:
            bits.append("the twin is pessimistic: the truth lies above the middle of the prediction more often than not")
        if s["mean_pit"] < TARGETS["mean_pit"][0]:
            bits.append("the twin is optimistic: the truth lies below the middle of the prediction more often than not")
        tail = ("Outside the target: " + "; ".join(bits) + ". Nothing was tuned; see the diagnosis below.")
    if s["z_sd"] < 0.85:
        tail += (f" The intervals are somewhat wider than needed: the actual errors are {s['z_sd']:.2f} times "
                 "the width the twin announces (1.00 would be exact).")
    return head + nums + tail


NOTES_PATH = Path(__file__).resolve().parent / "calibration_notes.md"


def _notes() -> list[str]:
    """Hand-written interpretation of the numbers (``calibration_notes.md``), appended to the report if present."""
    return [NOTES_PATH.read_text(encoding="utf-8").strip(), ""] if NOTES_PATH.exists() else []


def render(s: dict[str, Any], rows: list[dict], failures: list, params: dict[str, Any], runtime: float) -> str:
    def flag(k):
        return "met" if s["ok"][k] else "MISSED"
    targets = md_table(["Measure", "Result", "Standard error", "Target", "Status", "Prototype `twin/`"], [
        ("Coverage of the 90 % interval", pct(s["cov90"]), pct(s["se90"]), "85 - 95 %", flag("cov90"), "96 %"),
        ("Coverage of the 50 % interval", pct(s["cov50"]), pct(s["se50"]), "42 - 58 %", flag("cov50"), "n/a"),
        ("Mean PIT", f"{s['mean_pit']:.3f}", f"{s['se_pit']:.3f}", "0.45 - 0.55", flag("mean_pit"), "0.59")])
    expected = s["n"] / N_BINS
    peak = max(int(s["hist"].max()), 1)
    pit_rows = [(f"{k / N_BINS:.1f} - {(k + 1) / N_BINS:.1f}", int(c), f"{c / s['n']:.1%}",
                 "#" * int(round(30 * c / peak))) for k, c in enumerate(s["hist"])]
    cat = category_bias(rows)
    cat_table = md_table(["Category", "Simulated mean, 12 months", "Observed mean, 12 months",
                          "Observed - simulated"], [(c, f"{a:,.0f}", f"{b:,.0f}", f"{d:+,.0f}") for c, a, b, d in cat])
    return "\n".join([
        "# Calibration backtest (plan 06 §6)", "", "## Summary", "", verdict_text(s), "",
        f"Generated by `python modelling/validation/calibration.py` (users drawn with seed {DRAW_SEED}, "
        f"{params['n_paths']} simulated paths per user, request seed 0, runtime {runtime:.0f} s). All amounts CHF.",
        "", "## Targets", "", targets, "",
        "The standard error shows how much each figure moves by chance with this number of users: with "
        f"{s['n']} users a coverage figure is only known to about +/- 2 standard errors "
        f"(90 %: +/- {pct(2 * s['se90'])}, 50 %: +/- {pct(2 * s['se50'])}).", "",
        "## Method", "",
        f"1. {s['n']} users drawn with seed {DRAW_SEED} from the 1,200 synthetic users"
        + (f" ({len(failures)} further users failed, see below)." if failures else "."),
        f"2. For each user: peer priors built from months 1-12 (to {params['m12']}) of **all other** users "
        "(`build_peer_priors(history_end_month=..., exclude=[user])`); profile from months 1-12 only "
        "(`build_profile(..., history_end_month=..., peer_priors=...)`). Asserted per user: the profile ends in "
        "month 12 and its starting cash is the observed closing cash of month 12; the user is not in the priors.",
        f"3. Baseline (no events) simulated for months 13-24 ({params['m12']} -> {params['m24']}) in ledger mode "
        "(plan 03 §7.9: no inflation, wage growth, interest, returns, job loss, saving or flexibility cuts) with "
        f"{params['n_paths']} paths.",
        "4. The observed closing cash of month 24 is placed in the simulated distribution: PIT = share of simulated "
        "paths below it (mid-rank for ties); the 50 % / 90 % intervals are the 25-75 % and 5-95 % quantiles.",
        "5. Implementation note: the per-user peer features are memoised (`install_peer_cache`); the priors are "
        "identical to uncached ones, it only avoids re-reading 1,200 ledgers 200 times.", "",
        "## PIT histogram", "",
        "If the intervals are honest, the PIT values are uniform: each bin holds about "
        f"{expected:.0f} users. Too many in the middle bins means intervals too wide; too many in the outer bins "
        "means too narrow; a tilt to the right means the truth is higher than predicted (pessimistic twin). "
        f"Chi-square against uniform: {s['chi2']:.1f} (9 degrees of freedom; above 16.9 would be unlikely under "
        "perfect calibration). Graph: [calibration_pit.svg](calibration_pit.svg).", "",
        md_table(["PIT bin", "Users", "Share", "Bar"], pit_rows), "",
        "## Diagnostics (read-only, nothing is tuned)", "",
        md_table(["Quantity", "Value"], [
            ("Observed below the 5 % quantile", pct(s["below90"])), ("Observed above the 95 % quantile", pct(s["above90"])),
            ("Median PIT", f"{s['median_pit']:.3f}"),
            ("Mean standardised error z = (observed - simulated mean) / simulated sd (ideal 0)", f"{s['z_mean']:+.3f}"),
            ("Sd of z (ideal 1; below 1 = intervals too wide)", f"{s['z_sd']:.3f}"),
            ("Median error, observed - simulated median", f"CHF {s['bias_median']:+,.0f}"),
            ("Mean error, observed - simulated mean", f"CHF {s['bias_mean']:+,.0f}"),
            ("Median simulated sd of closing cash", f"CHF {s['sd_sim_median']:,.0f}"),
            ("Sd of the actual errors over users", f"CHF {s['sd_err']:,.0f}")]), "",
        "### By employment status", "",
        md_table(["Status", "Users", "50 % coverage", "90 % coverage", "Mean PIT", "Mean z"], by_status(rows)), "",
        "### Where does the bias come from? Annual totals by category", "",
        "Mean over users of the 12-month total of each category: what the twin expects (mean over paths) against "
        "what the data shows. Inflows positive, outflows negative; sorted by the size of the gap. "
        "The last two rows compare the total of the modelled categories and the real change of the cash balance "
        "(a difference between them would be money the profile categories do not capture).", "", cat_table, "",
        *_notes(), "## Failures", "", "none" if not failures else "\n".join(f"- `{p}`: {m}" for p, m in failures[:10]), ""])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--n-users", type=int, default=200)
    parser.add_argument("--n-paths", type=int, default=2000)
    parser.add_argument("--out", type=Path, default=REPORTS_DIR)
    args = parser.parse_args(argv)
    install_peer_cache()
    m12, m24 = history_and_target_months()
    ids = draw_users(list_profile_ids(), args.n_users)
    t0 = time.perf_counter()
    rows, failures = run_backtest(ids, m12, m24, args.n_paths)
    runtime = time.perf_counter() - t0
    s = summarise(rows)
    params = {"n_paths": args.n_paths, "m12": m12, "m24": m24}
    path = write_report("calibration.md", render(s, rows, failures, params, runtime), args.out)
    write_report("calibration_pit.svg", pit_svg(s["hist"]), args.out)
    print(f"{s['n']} users in {runtime:.0f} s; coverage 50 % {s['cov50']:.3f}, 90 % {s['cov90']:.3f}, "
          f"mean PIT {s['mean_pit']:.3f}; targets met: {s['ok']}; failures {len(failures)}; wrote {path}")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
