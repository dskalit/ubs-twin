"""Bayesian Financial Twin: learn a person's money habits from the ledger, then simulate futures.

State each month: cash, investments, debt.  Net worth = cash + investments - debt.
Transition:   x[t+1] = F(x[t], decision[t], shocks[t]; theta)
where theta (income level, spending level, shock frequencies...) is drawn from the
posterior once per simulated path, and shocks are drawn every month.

All amounts are CHF per month unless stated otherwise. This is an educational scenario
engine, not a forecast or financial advice.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from .bayes import NIG, BetaBernoulli, lognormal_mean

TWIN_DIR = Path(__file__).resolve().parent
DATA_DIR = TWIN_DIR.parent / "Data"
CONFIG_DIR = TWIN_DIR / "config"
CACHE_DIR = TWIN_DIR / ".cache"

# Continuous monthly streams: log-normal amounts, one value every month.
STREAMS = {
    "income": ("salary_or_support",),
    "fixed_costs": ("housing_rent", "health_insurance", "telecom", "transport", "utilities"),
    "living_costs": ("groceries", "restaurants", "retail", "leisure", "pharmacy"),
}
# Discrete events: name -> (ledger category, sign, calendar months it can occur in; None = any).
# Calendar restrictions mirror the ledger: study costs only in February/September,
# bonuses only in December.
EVENTS = {
    "unexpected_expense": ("unexpected_expense", -1, None),
    "travel": ("travel", -1, None),
    "study_costs": ("education", -1, (2, 9)),
    "bonus": ("annual_bonus", +1, (12,)),
}

# Prior settings (documented modelling choices, not facts).
STREAM_KAPPA0 = 1e-3   # the level of income/costs is learned from the person alone ...
STREAM_ALPHA0 = 3.0    # ... while month-to-month noise borrows strength from peers
EVENT_STRENGTH = 12.0  # peers' event rate counts as 12 pseudo-months of evidence
SEVERITY_KAPPA0 = 2.0
SEVERITY_ALPHA0 = 3.0


# ----------------------------------------------------------------------------- data

def load_monthly(data_dir: Path = DATA_DIR) -> pd.DataFrame:
    """Monthly totals (positive CHF) per (profile_id, 'YYYY-MM') and category, cached."""
    src = data_dir / "synthetic-transactions.csv"
    cache = CACHE_DIR / "monthly.csv"
    if cache.exists() and cache.stat().st_mtime >= src.stat().st_mtime:
        return pd.read_csv(cache, index_col=[0, 1])
    t = pd.read_csv(src, usecols=["profile_id", "date", "category", "amount_chf"])
    t["month"] = t["date"].str[:7]
    m = (t.groupby(["profile_id", "month", "category"])["amount_chf"].sum().abs()
           .unstack(fill_value=0.0))
    CACHE_DIR.mkdir(exist_ok=True)
    m.to_csv(cache)
    return m


def load_table(name: str, data_dir: Path = DATA_DIR) -> pd.DataFrame:
    return pd.read_csv(data_dir / name)


def _calendar_months(index) -> np.ndarray:
    return np.array([int(s[5:7]) for s in index])


def _eligible(months: np.ndarray, allowed) -> np.ndarray:
    return np.ones(len(months), bool) if allowed is None else np.isin(months, allowed)


# ----------------------------------------------------------------------------- priors

@dataclass(frozen=True)
class Priors:
    group: str
    streams: dict[str, NIG]
    events: dict[str, tuple[BetaBernoulli, NIG]]


def population_priors(monthly: pd.DataFrame, profiles: pd.DataFrame, group: str | None) -> Priors:
    """Priors from peers with the same employment status (all profiles if group is None)."""
    ids = profiles["profile_id"] if group is None else \
        profiles.loc[profiles["employment_status"] == group, "profile_id"]
    peers = monthly[monthly.index.get_level_values(0).isin(set(ids))]
    everyone = monthly

    streams = {}
    for name, cats in STREAMS.items():
        x = peers[list(cats)].sum(axis=1)
        x = np.log(x[x > 0])
        by_person = x.groupby(level=0)
        streams[name] = NIG(mu=float(by_person.mean().median()), kappa=STREAM_KAPPA0,
                            alpha=STREAM_ALPHA0,
                            beta=float(by_person.var().median()) * (STREAM_ALPHA0 - 1))

    events = {}
    cal = _calendar_months(peers.index.get_level_values(1))
    for name, (cat, _, allowed) in EVENTS.items():
        col = peers[cat].to_numpy() if cat in peers else np.zeros(len(peers))
        elig = _eligible(cal, allowed)
        rate = (col[elig] > 0).mean() if elig.any() else 0.0
        occ = BetaBernoulli(a=rate * EVENT_STRENGTH + 0.5, b=(1 - rate) * EVENT_STRENGTH + 0.5)
        amounts = col[col > 0]
        if amounts.size < 10:  # too few peers with this event: use everyone's amounts
            amounts = everyone[cat].to_numpy()
            amounts = amounts[amounts > 0]
        logs = np.log(amounts)
        sev = NIG(mu=float(logs.mean()), kappa=SEVERITY_KAPPA0, alpha=SEVERITY_ALPHA0,
                  beta=float(logs.var()) * (SEVERITY_ALPHA0 - 1))
        events[name] = (occ, sev)
    return Priors(group=group or "all", streams=streams, events=events)


# ----------------------------------------------------------------------------- person

@dataclass(frozen=True)
class PersonModel:
    profile_id: str
    months_observed: tuple[str, ...]
    streams: dict[str, NIG]
    events: dict[str, tuple[BetaBernoulli, NIG]]

    def expected_monthly_flow(self, rng: np.random.Generator, n: int = 4000) -> np.ndarray:
        """Posterior draws of the expected monthly net cash flow (CHF), averaged over the year."""
        flow = np.zeros(n)
        for name, nig in self.streams.items():
            mu, s = nig.sample(rng, n)
            flow += lognormal_mean(mu, s) * (1 if name == "income" else -1)
        for name, (occ, sev) in self.events.items():
            _, sign, allowed = EVENTS[name]
            share = 1.0 if allowed is None else len(allowed) / 12
            mu, s = sev.sample(rng, n)
            flow += sign * share * occ.sample(rng, n) * lognormal_mean(mu, s)
        return flow


def fit_person(monthly: pd.DataFrame, profile_id: str, priors: Priors,
               upto: int | None = None) -> PersonModel:
    """Update the peer priors with this person's ledger (optionally only the first `upto` months)."""
    hist = monthly.loc[profile_id].sort_index()
    if upto is not None:
        hist = hist.iloc[:upto]
    streams = {}
    for name, cats in STREAMS.items():
        x = hist[list(cats)].sum(axis=1)
        streams[name] = priors.streams[name].update(np.log(x[x > 0]))
    cal = _calendar_months(hist.index)
    events = {}
    for name, (cat, _, allowed) in EVENTS.items():
        col = hist[cat].to_numpy() if cat in hist else np.zeros(len(hist))
        elig = _eligible(cal, allowed)
        occ, sev = priors.events[name]
        events[name] = (occ.update(int((col[elig] > 0).sum()), int(elig.sum())),
                        sev.update(np.log(col[col > 0])))
    return PersonModel(profile_id, tuple(hist.index), streams, events)


# ----------------------------------------------------------------------------- scenarios

@dataclass
class Phase:
    start: int
    end: int
    income: dict | None              # None = keep the learned income
    employed: bool
    cost_multiplier: float = 1.0
    extra_monthly_costs_chf: float = 0.0
    events_off: tuple[str, ...] = ()
    tuition_annual_chf: float = 0.0


@dataclass
class Scenario:
    key: str
    label: str
    description: str
    phases: list[Phase]
    one_offs: list[dict] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)


def _resolve(value, profile_id: str, assumptions_table: pd.DataFrame, sources: list[str]):
    """Replace 'data:<parameter>' with the value from Data/scenario-assumptions.csv."""
    if isinstance(value, str) and value.startswith("data:"):
        param = value[5:]
        rows = assumptions_table[(assumptions_table.profile_id == profile_id)
                                 & (assumptions_table.parameter == param)]
        if rows.empty:
            raise ValueError(f"{param} not found in scenario-assumptions.csv for {profile_id}")
        row = rows.iloc[0]
        sources.append(f"{param} = {row.value} {row.unit} "
                       f"(scenario-assumptions.csv {row.assumption_id}: {row.notes})")
        return float(row.value)
    if isinstance(value, dict):
        return {k: _resolve(v, profile_id, assumptions_table, sources) for k, v in value.items()}
    return value


def load_scenarios(path: Path, horizon: int, assumptions_table: pd.DataFrame) -> dict[str, Scenario]:
    cfg = json.loads(path.read_text())
    pid = cfg["profile_id"]
    out = {}
    for key, s in cfg["scenarios"].items():
        sources: list[str] = list(s.get("sources", []))
        phases, start = [], 0
        for i, p in enumerate(s["phases"]):
            p = _resolve(p, pid, assumptions_table, sources)
            if "duration_years" in p:
                length = int(round(p["duration_years"] * 12))
            else:
                length = p.get("duration_months", horizon - start)
            end = horizon if i == len(s["phases"]) - 1 else min(start + length, horizon)
            phases.append(Phase(
                start=start, end=end,
                income=None if p.get("income", "learned") == "learned" else p["income"],
                employed=bool(p.get("employed", False)),
                cost_multiplier=float(p.get("cost_multiplier", 1.0)),
                extra_monthly_costs_chf=float(p.get("extra_monthly_costs_chf", 0.0)),
                events_off=tuple(p.get("events_off", ())),
                tuition_annual_chf=float(p.get("tuition_annual_chf", 0.0)),
            ))
            start = end
            if start >= horizon:
                break
        out[key] = Scenario(key, s["label"], s.get("description", ""), phases,
                            [_resolve(o, pid, assumptions_table, sources) for o in s.get("one_offs", [])],
                            sources)
    return out


# ----------------------------------------------------------------------------- simulation

@dataclass
class SimResult:
    scenario: str
    stress: str
    months: list[str]
    cash: np.ndarray          # (paths, months), end-of-month
    investments: np.ndarray
    debt: np.ndarray
    drivers: dict[str, np.ndarray]  # per-path summaries used to explain good and bad outcomes

    @property
    def net_worth(self) -> np.ndarray:
        return self.cash + self.investments - self.debt

    @property
    def liquid(self) -> np.ndarray:
        return self.cash + self.investments


def month_labels(start: str, n: int) -> list[str]:
    return [str(p) for p in pd.period_range(start, periods=n, freq="M")]


def simulate(person: PersonModel, start_state: dict, scenario: Scenario, assumptions: dict,
             horizon: int, start_month: str, n_paths: int = 5000, seed: int = 0,
             stress: dict | None = None, stress_name: str = "none",
             parameter_uncertainty: bool = True) -> SimResult:
    """Monte Carlo over the posterior (epistemic) and monthly shocks (aleatory)."""
    rng = np.random.default_rng(seed)
    N, T = n_paths, horizon
    stress = stress or {}
    A = {k: v for k, v in assumptions.items() if not k.startswith("_")}
    months = month_labels(start_month, T)
    cal = _calendar_months(months)

    def draw(nig: NIG):
        if parameter_uncertainty:
            return nig.sample(rng, N)
        mu, s = nig.point()
        return np.full(N, mu), np.full(N, s)

    stream_par = {name: draw(nig) for name, nig in person.streams.items()}
    event_par = {}
    for name, (occ, sev) in person.events.items():
        p = occ.sample(rng, N) if parameter_uncertainty else np.full(N, occ.mean)
        event_par[name] = (p, *draw(sev))

    # Macro paths: one inflation and wage-growth rate per path and year.
    years = T // 12 + 1
    infl = rng.normal(A["inflation_annual"]["mean"], A["inflation_annual"]["sd"], (N, years))
    wage = rng.normal(A["wage_growth_annual"]["mean"], A["wage_growth_annual"]["sd"], (N, years))
    infl_m = infl[:, np.arange(T) // 12] / 12
    if "extra_inflation_annual" in stress:
        lo, hi = stress.get("from_month", 0), stress.get("to_month", T)
        infl_m[:, lo:hi] += stress["extra_inflation_annual"] / 12
    price = np.cumprod(1 + infl_m, axis=1)
    wage_idx = np.cumprod(1 + wage[:, np.arange(T) // 12] / 12, axis=1)

    # Assumed (not learned) salaries: one "how good is the job really" multiplier per path and phase.
    salary_mult = {}
    for i, ph in enumerate(scenario.phases):
        if ph.income is not None:
            cv = float(ph.income.get("uncertainty_cv", 0.0)) if parameter_uncertainty else 0.0
            salary_mult[i] = np.exp(rng.normal(-0.5 * cv ** 2, cv, N)) if cv > 0 else np.ones(N)
    phase_of = np.empty(T, int)
    for i, ph in enumerate(scenario.phases):
        phase_of[ph.start:ph.end] = i

    hazard = A["job_loss_monthly_probability"]["value"]
    mean_unemp = A["unemployment_duration_months"]["value"]
    replacement = A["unemployment_replacement_rate"]["value"]
    min_contrib = A["unemployment_min_contribution_months"]["value"]
    r_od = A["overdraft_interest_annual"]["value"] / 12
    r_cash = A["cash_interest_annual"]["value"] / 12
    r_mu = A["investment_return_annual"]["mean"] / 12
    r_sd = A["investment_return_annual"]["sd"] / np.sqrt(12)

    cash = np.full(N, float(start_state["cash"]))
    inv = np.full(N, float(start_state.get("investments", 0.0)))
    debt = np.full(N, float(start_state.get("debt", 0.0)))
    debt_rate = float(start_state.get("debt_rate", 0.0)) / 12
    debt_pay = float(start_state.get("debt_payment", 0.0))

    contrib = np.zeros(N)            # months of insured employment (for unemployment benefits)
    unemp_left = np.zeros(N, int)
    benefits = np.zeros(N, bool)
    d_unemp = np.zeros(N)
    d_unexpected = np.zeros(N)
    d_ret = np.zeros(N)

    out_c, out_i, out_d = (np.empty((N, T)) for _ in range(3))
    one_offs = list(scenario.one_offs) + ([stress["one_off"]] if "one_off" in stress else [])

    for t in range(T):
        i = phase_of[t]
        ph = scenario.phases[i]

        # Income ------------------------------------------------------------------
        if ph.income is None:
            mu, s = stream_par["income"]
            income = np.exp(rng.normal(mu, s))
        else:
            cv = float(ph.income.get("monthly_cv", 0.0))
            income = (ph.income["net_monthly_chf"] * salary_mult[i]
                      * np.exp(rng.normal(-0.5 * cv ** 2, cv, N)))
        income = income * wage_idx[:, t]

        if ph.employed:
            working = unemp_left == 0
            lost = working & (rng.random(N) < hazard)
            if stress.get("job_loss_at_month") == t:
                lost = working.copy()
            if lost.any():
                dur = (np.full(lost.sum(), stress["duration_months"])
                       if stress.get("job_loss_at_month") == t
                       else rng.geometric(1 / mean_unemp, lost.sum()))
                unemp_left[lost] = dur
                benefits[lost] = contrib[lost] >= min_contrib
            out_of_work = unemp_left > 0
            contrib[~out_of_work] += 1
            income = np.where(out_of_work, np.where(benefits, replacement * income, 0.0), income)
            d_unemp += out_of_work
            unemp_left = np.maximum(unemp_left - 1, 0)
        else:
            unemp_left[:] = 0

        # Costs ------------------------------------------------------------------
        fixed = np.exp(rng.normal(*stream_par["fixed_costs"]))
        if "fixed_cost_increase" in stress and t >= stress.get("from_month", 0):
            fixed = fixed * (1 + stress["fixed_cost_increase"])
        living = np.exp(rng.normal(*stream_par["living_costs"]))
        costs = ((fixed + living) * ph.cost_multiplier + ph.extra_monthly_costs_chf) * price[:, t]

        # Events -----------------------------------------------------------------
        events = np.zeros(N)
        for name, (p, mu, s) in event_par.items():
            _, sign, allowed = EVENTS[name]
            if name in ph.events_off or (allowed is not None and cal[t] not in allowed):
                continue
            hit = rng.random(N) < p
            amount = np.exp(rng.normal(mu, s)) * hit
            if sign < 0:
                amount = amount * price[:, t]
                if name == "unexpected_expense":
                    d_unexpected += amount
            else:
                amount = amount * wage_idx[:, t] * (unemp_left == 0)
            events += sign * amount

        tuition = 0.0
        if ph.tuition_annual_chf and (t - ph.start) % 6 == 0:
            tuition = ph.tuition_annual_chf / 2  # two semester instalments a year
        lump = sum(o["amount_chf"] for o in one_offs if o["month"] == t)

        # State update -----------------------------------------------------------
        cash = cash + income - costs + events - tuition - lump
        cash = np.where(cash < 0, cash * (1 + r_od), cash * (1 + r_cash))
        ret = rng.normal(r_mu - 0.5 * r_sd ** 2, r_sd, N)
        if stress.get("crash_month") == t:
            ret = ret + np.log1p(stress["investment_shock"])
        inv = inv * np.exp(ret)
        d_ret += ret
        debt = np.maximum(debt * (1 + debt_rate) - debt_pay, 0.0)

        out_c[:, t], out_i[:, t], out_d[:, t] = cash, inv, debt

    drivers = {
        "months without a job": d_unemp,
        "unexpected expenses (CHF)": d_unexpected,
        "average inflation (%/yr)": infl[:, :max(1, T // 12)].mean(axis=1) * 100,
        "monthly living costs (CHF)": lognormal_mean(*stream_par["living_costs"]),
    }
    if salary_mult:
        drivers["salary vs assumption (%)"] = (np.mean(list(salary_mult.values()), axis=0) - 1) * 100
    if start_state.get("investments", 0) > 0:
        drivers["investment return (%/yr)"] = d_ret / T * 12 * 100
    return SimResult(scenario.key, stress_name, months, out_c, out_i, out_d, drivers)


def neutral_assumptions(assumptions: dict) -> dict:
    """Assumptions with the external world switched off (for back-testing against the ledger)."""
    a = json.loads(json.dumps(assumptions))
    for k in ("inflation_annual", "wage_growth_annual"):
        a[k].update(mean=0.0, sd=0.0)
    a["job_loss_monthly_probability"]["value"] = 0.0
    a["overdraft_interest_annual"]["value"] = 0.0
    a["cash_interest_annual"]["value"] = 0.0
    return a
