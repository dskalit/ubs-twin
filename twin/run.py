"""Run the Bayesian Financial Twin for one profile.

    python3 -m twin.run --profile P00001                 # start from the latest observed month
    python3 -m twin.run --profile P00001 --start opening # start from the ledger's opening balance

Prints a report and writes charts plus a JSON summary to twin/output/.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import model as M

OUT_DIR = M.TWIN_DIR / "output"
PCTS = (5, 25, 50, 75, 95)


# ----------------------------------------------------------------------------- setup

def start_state(profile_id: str, mode: str, monthly: pd.DataFrame) -> tuple[dict, str]:
    """Current financial state and the first simulated month."""
    profiles = M.load_table("synthetic-profiles.csv").set_index("profile_id")
    assets = M.load_table("synthetic-assets.csv")
    liabs = M.load_table("synthetic-liabilities.csv")
    inv = assets[(assets.profile_id == profile_id) & (assets.asset_type != "cash")].value_chf.sum()
    debt_rows = liabs[liabs.profile_id == profile_id]
    debt = debt_rows.opening_principal_chf.sum()
    rate = float((debt_rows.opening_principal_chf * debt_rows.annual_interest_rate).sum() / debt) if debt else 0.0
    state = {"investments": float(inv), "debt": float(debt), "debt_rate": rate,
             "debt_payment": float(debt_rows.monthly_payment_chf.sum())}
    months = sorted(monthly.loc[profile_id].index)
    if mode == "opening":
        state["cash"] = float(profiles.loc[profile_id, "opening_cash_chf"])
        return state, months[0]
    balances = M.load_table("synthetic-cash-balances.csv")
    last = balances[balances.profile_id == profile_id].sort_values("month").iloc[-1]
    state["cash"] = float(last.closing_cash_chf)
    return state, str(pd.Period(last.month, "M") + 1)


def horizon_for(goals: pd.DataFrame, start_month: str) -> int:
    start = pd.Period(start_month, "M")
    if goals.empty:
        return 60
    last = max(pd.Period(d[:7], "M") for d in goals.target_date)
    return int(np.clip((last - start).n + 1, 36, 120))


def goal_index(target_date: str, start_month: str, horizon: int) -> int | None:
    i = (pd.Period(target_date[:7], "M") - pd.Period(start_month, "M")).n
    return i if 0 <= i < horizon else None


# ----------------------------------------------------------------------------- summaries

def summarize(res: M.SimResult, goals: pd.DataFrame, start_month: str) -> dict:
    nw, cash = res.net_worth, res.cash
    end = nw[:, -1]
    neg_months = (cash < 0).sum(axis=1)
    out = {
        "net_worth_end_pcts": {p: float(np.percentile(end, p)) for p in PCTS},
        "p_overdraft_at_end": float((cash[:, -1] < 0).mean()),
        "p_overdraft_ever": float((cash.min(axis=1) < 0).mean()),
        "median_months_in_overdraft": float(np.median(neg_months)),
        "goals": {},
    }
    for g in goals.itertuples():
        i = goal_index(g.target_date, start_month, cash.shape[1])
        if i is not None:
            out["goals"][g.goal_name] = {
                "target_chf": g.target_amount_chf, "date": g.target_date,
                "probability": float((res.liquid[:, i] >= g.target_amount_chf).mean())}
    return out


def drivers_table(res: M.SimResult) -> pd.DataFrame:
    """What the worst 10% of futures had in common, compared with the rest."""
    end = res.net_worth[:, -1]
    worst = end <= np.percentile(end, 10)
    rows = {}
    for name, v in res.drivers.items():
        if np.ptp(v) == 0:
            continue
        rows[name] = {"worst 10%": v[worst].mean(), "other 90%": v[~worst].mean()}
    return pd.DataFrame(rows).T


def learning_curve(monthly, profile_id, priors, rng) -> pd.DataFrame:
    """How the posterior of the expected monthly net cash flow narrows as months are observed."""
    rows = []
    n_obs = len(monthly.loc[profile_id])
    for k in sorted({3, 6, 12, n_obs}):
        draws = M.fit_person(monthly, profile_id, priors, upto=k).expected_monthly_flow(rng)
        lo, med, hi = np.percentile(draws, [5, 50, 95])
        rows.append({"months observed": k, "5%": lo, "median": med, "95%": hi, "90% width": hi - lo})
    return pd.DataFrame(rows).set_index("months observed")


def backtest(monthly, profiles, assumptions, n_profiles: int, seed: int) -> dict:
    """Fit on the first 12 months, simulate the next 12 from the observed month-12 cash, and
    check how often the observed month-24 cash falls inside the 90% interval."""
    balances = M.load_table("synthetic-cash-balances.csv").set_index(["profile_id", "month"])
    rng = np.random.default_rng(seed)
    ids = rng.choice(profiles.profile_id.to_numpy(), size=min(n_profiles, len(profiles)), replace=False)
    neutral = M.neutral_assumptions(assumptions)
    scen = M.Scenario("status_quo", "Nothing changes", "", [M.Phase(0, 12, None, False)])
    priors_cache: dict[str, M.Priors] = {}
    hits, pit = 0, []
    for pid in ids:
        group = profiles.set_index("profile_id").loc[pid, "employment_status"]
        if group not in priors_cache:
            priors_cache[group] = M.population_priors(monthly, profiles, group)
        months = sorted(monthly.loc[pid].index)
        person = M.fit_person(monthly, pid, priors_cache[group], upto=12)
        cash12 = balances.loc[(pid, months[11]), "closing_cash_chf"]
        res = M.simulate(person, {"cash": cash12}, scen, neutral, 12, months[12], n_paths=2000,
                         seed=int(rng.integers(1 << 31)))
        observed = balances.loc[(pid, months[23]), "closing_cash_chf"]
        lo, hi = np.percentile(res.cash[:, -1], [5, 95])
        hits += lo <= observed <= hi
        pit.append((res.cash[:, -1] < observed).mean())
    return {"profiles": len(ids), "coverage_90": hits / len(ids),
            "pit_mean": float(np.mean(pit)), "pit_sd": float(np.std(pit))}


# ----------------------------------------------------------------------------- charts

BLUE_90, BLUE_50, BLUE_LINE = "#cce3fd", "#84b9f3", "#1b64be"
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
SEQ = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]


def _style(ax):
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(AXIS)
    ax.tick_params(colors=INK2, labelsize=9, length=0)


def fan_chart(results, scenarios, summaries, goals, start_month, path: Path, title: str):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter

    keys = list(results)
    cols = 2
    rows = int(np.ceil(len(keys) / cols))
    fig, axes = plt.subplots(rows, cols, figsize=(12, 4.2 * rows), sharey=True, squeeze=False)
    for ax, key in zip(axes.flat, keys):
        res = results[key]
        x = pd.PeriodIndex(res.months, freq="M").to_timestamp()
        p = np.percentile(res.net_worth, PCTS, axis=0)
        ax.fill_between(x, p[0], p[4], color=BLUE_90, linewidth=0)
        ax.fill_between(x, p[1], p[3], color=BLUE_50, linewidth=0)
        ax.plot(x, p[2], color=BLUE_LINE, linewidth=2)
        ax.axhline(0, color=AXIS, linewidth=1)
        for g in goals.itertuples():
            i = goal_index(g.target_date, start_month, len(x))
            if i is None:
                continue
            prob = summaries[key]["goals"][g.goal_name]["probability"]
            ax.plot(x[i], g.target_amount_chf, "o", ms=7, color=INK, mec="white", mew=2)
            ax.annotate(f"{g.goal_name}\n{prob:.0%} chance", (x[i], g.target_amount_chf),
                        xytext=(-8, 6), textcoords="offset points", ha="right", fontsize=8, color=INK2,
                        bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="none", alpha=0.85))
        ax.annotate(f"median {p[2][-1]:,.0f}", (x[-1], p[2][-1]), xytext=(4, 0),
                    textcoords="offset points", fontsize=8, color=INK, va="center")
        ax.set_title(scenarios[key].label, loc="left", fontsize=11, color=INK)
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v/1000:,.0f}k"))
        _style(ax)
    for ax in axes.flat[len(keys):]:
        ax.set_visible(False)
    top = 1 - 0.75 / fig.get_figheight()
    fig.text(0.01, 1 - 0.25 / fig.get_figheight(), title, ha="left", va="top", fontsize=13, color=INK)
    fig.text(0.01, 1 - 0.52 / fig.get_figheight(),
             "Net worth in CHF. Line = median future; dark band = middle 50%; light band = 90% of "
             "simulated futures. Simulations under stated assumptions, not forecasts.",
             va="top", fontsize=9, color=INK2)
    fig.tight_layout(rect=(0, 0, 0.97, top))
    fig.savefig(path, dpi=150, facecolor="white")
    plt.close(fig)


def stress_chart(matrix: pd.DataFrame, nw: pd.DataFrame, path: Path, title: str):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import BoundaryNorm, ListedColormap

    cmap = ListedColormap(SEQ)
    norm = BoundaryNorm(np.linspace(0, 1, len(SEQ) + 1), cmap.N)
    fig, ax = plt.subplots(figsize=(1.9 * matrix.shape[1] + 2.5, 0.9 * matrix.shape[0] + 1.8))
    ax.imshow(matrix.to_numpy(), cmap=cmap, norm=norm, aspect="auto")
    for (r, c), v in np.ndenumerate(matrix.to_numpy()):
        dark = norm(v) >= 3
        ax.text(c, r, f"{v:.0%}\nmedian {nw.iat[r, c]/1000:,.0f}k", ha="center", va="center",
                fontsize=8.5, color="white" if dark else INK)
    import textwrap
    ax.set_xticks(range(matrix.shape[1]), [textwrap.fill(c, 18) for c in matrix.columns],
                  fontsize=8.5, color=INK2)
    ax.set_yticks(range(matrix.shape[0]), matrix.index, fontsize=9, color=INK)
    ax.set_xticks(np.arange(-.5, matrix.shape[1]), minor=True)
    ax.set_yticks(np.arange(-.5, matrix.shape[0]), minor=True)
    ax.grid(which="minor", color="white", linewidth=2)
    ax.tick_params(which="both", length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_title(title, loc="left", fontsize=12, color=INK)
    fig.tight_layout()
    fig.savefig(path, dpi=150, facecolor="white")
    plt.close(fig)


# ----------------------------------------------------------------------------- main

def chf(v: float) -> str:
    return f"{v:,.0f}"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--profile", default="P00001")
    ap.add_argument("--scenarios", type=Path, help="defaults to twin/config/scenarios_<profile>.json")
    ap.add_argument("--start", choices=("latest", "opening"), default="latest")
    ap.add_argument("--paths", type=int, default=5000)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--backtest", type=int, default=200, help="profiles in the calibration check (0 = skip)")
    ap.add_argument("--no-plots", action="store_true")
    args = ap.parse_args(argv)

    pid = args.profile
    monthly = M.load_monthly()
    profiles = M.load_table("synthetic-profiles.csv")
    prof = profiles.set_index("profile_id").loc[pid]
    goals = M.load_table("synthetic-goals.csv").query("profile_id == @pid")
    assumptions = json.loads((M.CONFIG_DIR / "assumptions.json").read_text())
    stresses = {k: v for k, v in json.loads((M.CONFIG_DIR / "stress_tests.json").read_text()).items()
                if not k.startswith("_")}

    state, start_month = start_state(pid, args.start, monthly)
    horizon = horizon_for(goals, start_month)
    scenarios = M.load_scenarios(args.scenarios or M.CONFIG_DIR / f"scenarios_{pid}.json", horizon,
                                 M.load_table("scenario-assumptions.csv"))
    priors = M.population_priors(monthly, profiles, prof.employment_status)
    person = M.fit_person(monthly, pid, priors)
    rng = np.random.default_rng(args.seed)

    print(f"\n=== {prof.display_name} ({pid}), {prof.age_at_start}, {prof.employment_status}, {prof.city}")
    print(f"Starting state ({args.start}, simulation starts {start_month}, horizon {horizon} months):")
    print(f"  cash {chf(state['cash'])} | investments {chf(state['investments'])} | debt {chf(state['debt'])}")
    if state["cash"] < 0:
        print("  Cash is negative: the ledger flags this as 'requires financing' "
              f"(modelled as an overdraft at {assumptions['overdraft_interest_annual']['value']:.0%}/yr).")

    print(f"\nWhat the twin learned ({len(person.months_observed)} months, priors from "
          f"{priors.group} peers), CHF per month:")
    for name, nig in person.streams.items():
        mu, s = nig.sample(rng, 4000)
        lo, med, hi = np.percentile(np.exp(mu + s ** 2 / 2), [5, 50, 95])
        print(f"  {name:<20} {chf(med):>8}  (90% credible {chf(lo)}-{chf(hi)}), "
              f"month-to-month noise ±{np.median(s):.0%}")
    for name, (occ, sev) in person.events.items():
        mu, s = sev.point()
        _, _, allowed = M.EVENTS[name]
        when = "per month" if allowed is None else f"per eligible month {allowed}"
        print(f"  {name:<20} p={occ.mean:.1%} {when}, typical size {chf(np.exp(mu))}")

    lc = learning_curve(monthly, pid, priors, rng)
    print("\nTwin updating: expected monthly net cash flow as more months are observed")
    print(lc.round(0).to_string())

    results, summaries = {}, {}
    for key, sc in scenarios.items():
        results[key] = M.simulate(person, state, sc, assumptions, horizon, start_month,
                                  n_paths=args.paths, seed=args.seed)
        summaries[key] = summarize(results[key], goals, start_month)

    print(f"\nScenarios ({args.paths} simulated futures each, random shocks only)")
    rows = []
    for key, s in summaries.items():
        q = s["net_worth_end_pcts"]
        row = {"scenario": scenarios[key].label, "net worth P5": chf(q[5]), "median": chf(q[50]),
               "P95": chf(q[95]), "overdraft at end": f"{s['p_overdraft_at_end']:.0%}",
               "months in overdraft": f"{s['median_months_in_overdraft']:.0f}"}
        for g, gv in s["goals"].items():
            row[g] = f"{gv['probability']:.0%}"
        rows.append(row)
    print(pd.DataFrame(rows).set_index("scenario").to_string())

    # Stress tests reuse the same seed (common random numbers): differences come from the shock.
    p_mat, nw_mat, stress_summ = {}, {}, {}
    for skey, st in stresses.items():
        for key, sc in scenarios.items():
            res = results[key] if skey == "none" else M.simulate(
                person, state, sc, assumptions, horizon, start_month, n_paths=args.paths,
                seed=args.seed, stress=st, stress_name=skey)
            s = summaries[key] if skey == "none" else summarize(res, goals, start_month)
            p_mat.setdefault(st["label"], {})[scenarios[key].label] = s["p_overdraft_at_end"]
            nw_mat.setdefault(st["label"], {})[scenarios[key].label] = s["net_worth_end_pcts"][50]
            stress_summ.setdefault(key, {})[skey] = s
    p_df, nw_df = pd.DataFrame(p_mat), pd.DataFrame(nw_mat)
    print("\nStress tests: median net worth at the end (CHF) / chance of still being in overdraft")
    print((nw_df.map(chf) + " / " + p_df.map(lambda v: f"{v:.0%}")).to_string())

    print("\nWhat the worst 10% of futures had in common (random shocks only)")
    for key, res in results.items():
        print(f"  {scenarios[key].label}")
        print("    " + drivers_table(res).round(1).to_string().replace("\n", "\n    "))

    bt = None
    if args.backtest:
        bt = backtest(monthly, profiles, assumptions, args.backtest, args.seed)
        print(f"\nOut-of-sample check on {bt['profiles']} profiles (fit months 1-12, predict month 24): "
              f"observed cash inside the 90% interval {bt['coverage_90']:.0%} of the time "
              f"(ideal 90%); mean PIT {bt['pit_mean']:.2f} (ideal 0.50)")

    print("\nAssumptions still marked placeholder/to_verify:")
    for k, v in assumptions.items():
        if not k.startswith("_") and v.get("status") != "sourced":
            print(f"  [{v['status']}] {k}: {v['source']}")
    for sc in scenarios.values():
        for src in sc.sources:
            print(f"  [{sc.label}] {src}")

    OUT_DIR.mkdir(exist_ok=True)
    (OUT_DIR / f"{pid}_summary.json").write_text(json.dumps({
        "profile_id": pid, "start": args.start, "start_month": start_month, "horizon_months": horizon,
        "start_state": state, "scenarios": stress_summ, "learning_curve": lc.reset_index().to_dict("records"),
        "backtest": bt}, indent=2, default=float))
    if not args.no_plots:
        name = prof.display_name
        fan_chart(results, scenarios, summaries, goals, start_month, OUT_DIR / f"{pid}_futures.png",
                  f"{name}: how each decision could play out")
        stress_chart(p_df, nw_df, OUT_DIR / f"{pid}_stress.png",
                     f"{name}: chance of still needing financing at the end, by decision and shock")
    print(f"\nWrote {OUT_DIR}/{pid}_summary.json" + ("" if args.no_plots else " and charts"))


if __name__ == "__main__":
    main()
