"""The monthly step (plan 03 §7.7). Order of operations in month ``t`` (tests rely on it):

1. apply the timeline for ``t`` (items active, context);
2. employment process (§7.5);
3. income items -> ``inflow_t``; cost items (flexibility from ``cash_{t-1}``) -> ``outflow_t``;
   debt payments are cost items;
4. ``cash += inflow − outflow``;
5. saving: if ``cash > emergency_buffer + saving_amount`` move ``saving_amount`` to investments;
6. interest: ``cash < 0``: overdraft rate; ``cash > 0``: savings rate; debts accrue interest;
7. investments ``· exp(ret_t)``;
8. record balances and tallies.

Accounting identity (every path, every month): ``cash_t − cash_{t−1} = inflow_t − outflow_t − saving_t + interest_t``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from fintwin.engine.config import load_engine_config
from fintwin.engine.employment import CURRENT, EmploymentRuntime, GroupMonth
from fintwin.engine.items import Item
from fintwin.engine.months import month_index
from fintwin.engine.params import DrawnParams
from fintwin.engine.streams import StreamFactory
from fintwin.engine.timeline import Timeline
from fintwin.profile.models import Profile


@dataclass
class StepResult:
    """Raw arrays of one run; ``simulate.BranchRun`` wraps them."""

    cash: np.ndarray
    investments: np.ndarray
    price_index: np.ndarray
    inflow: np.ndarray
    outflow: np.ndarray
    saving: np.ndarray
    interest: np.ndarray
    unfunded: np.ndarray
    item_ids: list[str]
    item_means: np.ndarray
    tallies: dict[str, np.ndarray]
    capped_share: float
    extra: dict = field(default_factory=dict)


class Simulator:
    """Runs the months of one branch for ``N`` paths (vectorised over paths)."""

    def __init__(self, profile: Profile, timeline: Timeline, factory: StreamFactory, params: DrawnParams,
                 freeze: frozenset[str], ledger: bool) -> None:
        self.profile, self.tl, self.factory, self.p = profile, timeline, factory, params
        self.freeze, self.ledger = freeze, ledger
        self.N, self.T = factory.n_paths, timeline.T
        cfg = load_engine_config()
        self.floor = (-np.inf if ledger else
                      min(-float(cfg["credit_limit_chf"]), float(profile.state.cash_chf)))
        self.factor_clip = tuple(cfg["factor_clip"])
        self.ratio_clip = tuple(cfg["lifestyle_ratio_clip"])
        self.cv = float(cfg["salary_monthly_cv"])
        self.frozen_shocks = "shocks" in freeze
        self.P, self.W = self._indices()
        self.life: dict[str, np.ndarray] = {}
        self.planned_now: dict[str, np.ndarray] = {}
        self.first_month = month_index(timeline.start_month)
        self._groups = {g.group_id: g for g in timeline.groups}
        self.captured = 0.0
        self.occurred = 0.0

    # -- indices ------------------------------------------------------------------------------------
    def _indices(self) -> tuple[np.ndarray, np.ndarray]:
        """Price index P_t and wage index W_t (N, T), 1 at t = 0 (plan 03 §7.1)."""
        if self.ledger:
            return np.ones((self.N, self.T)), np.ones((self.N, self.T))
        year = np.arange(self.T) // 12
        out = []
        for annual in (self.p.inflation, self.p.wage):
            monthly = (1.0 + annual[:, year]) ** (1.0 / 12.0)
            monthly[:, 0] = 1.0
            out.append(np.cumprod(monthly, axis=1))
        return out[0], out[1]

    # -- amounts ------------------------------------------------------------------------------------
    def _index(self, item: Item, t: int):
        if item.index == "price":
            return self.P[:, t]
        if item.index == "wage":
            return self.W[:, t]
        return 1.0

    def _stream_amount(self, item: Item, t: int, eps: np.ndarray) -> np.ndarray:
        par = self.p.stream[item.category]
        e = np.zeros(self.N) if self.frozen_shocks else eps
        ref = item.ref_series[t] if item.ref_series is not None else float("nan")
        if item.kind == "context_stream" and not math.isnan(ref):
            if item.ref_default_factor or not item.ref_asof:
                factor = 1.0
            else:
                factor = np.clip(par.mu / item.ref_asof, *self.factor_clip)
            rel = np.where(par.mu > 1e-9, par.sigma / np.maximum(par.mu, 1e-9), 0.0)
            return np.maximum(0.0, ref * factor * (1.0 + e * rel))
        return np.maximum(0.0, par.mu + par.sigma * e)

    def _relocation_ratio(self, group_id: str, t: int, gross: dict[str, np.ndarray]) -> np.ndarray | float:
        """``net_pay(G_p, current canton) / net_pay(G_p, as_of canton)`` for the profile's current job after a
        move (plan 03 §4.3); 1 otherwise."""
        g = self._groups.get(group_id)
        if g is None or g.relocated is None or not g.relocated[t] or group_id not in gross:
            return 1.0
        pay, base = g.netpays[g.netpay_idx[t]], g.base_netpays[g.base_idx[t]]
        w = self.W[:, t]
        return pay.net_annual(gross[group_id], w) / np.maximum(base.net_annual(gross[group_id], w), 1.0)

    def _event_amount(self, item: Item, t: int, u: np.ndarray, z: np.ndarray) -> np.ndarray:
        par = self.p.event[item.category]
        calendar = (self.first_month + t) % 12 + 1
        if calendar not in par.eligible:
            return np.zeros(self.N)
        if self.frozen_shocks:
            return par.p * np.exp(par.mu + 0.5 * par.sbar ** 2)
        raw = np.exp(par.mu + par.sbar * z)
        occurs = u < par.p
        self.occurred += float(occurs.sum())
        self.captured += float((occurs & (raw > par.cap)).sum())
        return np.where(occurs, np.minimum(raw, par.cap), 0.0)

    def salary_gross(self, item: Item, t: int) -> np.ndarray:
        """Annual gross G of a job in month ``t`` for every path (plan 03 §7.2)."""
        spec = item.salary
        z = self.p.salary_z[spec.slot]
        g = np.exp(spec.mu_ln[t] + spec.sigma_ln[t] * z) * spec.workload[t]
        return g * self.W[:, t] / self.W[:, spec.anchor_t]

    def salary_net(self, item: Item, t: int, gross: np.ndarray) -> np.ndarray:
        spec = item.salary
        return spec.netpays[spec.netpay_idx[t]].net_monthly(gross, self.W[:, t])

    # -- lifestyle and planned changes ----------------------------------------------------------------
    def _start_month_changes(self, t: int) -> None:
        pref = self.profile.preferences.lifestyle_multiplier
        for lc in self.tl.lifestyle:
            if lc.from_t != t:
                continue
            item = self.tl.items[lc.salary_item]
            net = self.salary_net(item, t, self.salary_gross(item, t))
            mu_inc = self.p.stream["income_main"].mu if "income_main" in self.p.stream else np.zeros(self.N)
            if lc.keep_current:
                net = net + mu_inc
            ratio = np.where(mu_inc > 1.0, net / np.maximum(mu_inc, 1.0), self.ratio_clip[1])
            ratio = np.clip(ratio, *self.ratio_clip)
            for cat, eps in self.tl.elasticities.items():
                self.life[cat] = ratio ** (eps * pref)
        for spec in self.tl.planned:
            if spec.from_t == t:
                mult = self.p.planned[spec.index]
                self.planned_now[spec.category] = self.planned_now.get(spec.category, 1.0) * mult

    # -- the run ------------------------------------------------------------------------------------
    def run(self) -> StepResult:
        tl, N, T = self.tl, self.N, self.T
        prefs = self.profile.preferences
        m = tl.macro
        items = list(tl.items.values())
        ids = [i.item_id for i in items] + ["saving", "interest", "overdraft_interest", "unfunded"]
        means = np.zeros((len(ids), T))
        noise = {c: self.factory.monthly(f"noise/{c}") for c in self.p.stream}
        events = {c: self.factory.monthly(f"events/{c}") for c in self.p.event}
        returns = self.factory.monthly("macro/returns")
        salary_noise = {i.salary.slot: self.factory.monthly(f"noise/salary_{i.salary.slot}")
                        for i in items if i.salary is not None}
        rules = next((g.rules for g in tl.groups if g.rules is not None), None)
        emp = EmploymentRuntime(tl.groups, T, N, self.factory.monthly, frozen=self.frozen_shocks,
                                enabled=not self.ledger, initial_insured=tl.initial_insured,
                                framework_months=rules.framework_months if rules else 24)
        cash = np.full(N, self.profile.state.cash_chf, dtype=float)
        inv = np.full(N, self.profile.state.investments_chf, dtype=float)
        out = {k: np.zeros((N, T)) for k in ("cash", "inv", "inflow", "outflow", "saving", "interest", "unfunded")}
        shock_total = np.zeros(N)
        months_neg = np.zeros(N)
        months_limit = np.zeros(N)
        unfunded_total = np.zeros(N)
        ret_sum = np.zeros(N)
        gross_base: dict[str, np.ndarray] = {}
        r_pos = (1.0 + m.savings_rate) ** (1.0 / 12.0) - 1.0
        r_neg = (1.0 + m.overdraft_rate) ** (1.0 / 12.0) - 1.0
        saving_amount = 0.0 if self.ledger else prefs.monthly_saving_chf
        buffer = prefs.emergency_buffer_chf
        flex_cut = prefs.spending_flexibility_pct / 100.0
        for t in range(T):
            self._start_month_changes(t)
            eps = {c: s.normal() for c, s in noise.items()}
            ev = {c: (s.uniform(), s.normal()) for c, s in events.items()}
            ret_z = returns.normal()
            sal_noise = {k: s.normal() for k, s in salary_noise.items()} if self.cv > 0 else {}
            # 2. employment
            gross: dict[str, np.ndarray] = {}
            salary_gross: dict[str, np.ndarray] = {}
            for g in tl.groups:
                if not g.active[t]:
                    continue
                if g.salary_item is not None:
                    item = tl.items[g.salary_item]
                    gross[g.group_id] = salary_gross[item.item_id] = self.salary_gross(item, t)
                else:
                    if g.group_id not in gross_base:
                        mu = self.p.stream[g.base_item].mu * self.W[:, t]
                        base = g.base_netpays[g.base_idx[t]] if g.base_netpays else g.netpays[g.netpay_idx[t]]
                        gross_base[g.group_id] = (base.gross_from_net(mu, self.W[:, t]), self.W[:, t])
                    base, w0 = gross_base[g.group_id]
                    gross[g.group_id] = base * self.W[:, t] / w0
            states = emp.month(t, gross, self.W[:, t])
            # 3. items
            flex = (np.where(cash < buffer, 1.0 - flex_cut, 1.0)
                    if (flex_cut > 0 and not self.ledger) else None)
            inflow, outflow = np.zeros(N), np.zeros(N)
            flexible_out: list[tuple[int, np.ndarray]] = []
            for k, item in enumerate(items):
                if not item.active[t] or (self.ledger and item.kind == "debt"):
                    continue
                amt = self._item_amount(item, t, eps, ev, states, salary_gross, sal_noise, flex, gross)
                means[k, t] = float(amt.mean())
                if item.class_ == "shock":
                    shock_total += amt
                if item.direction == "in":
                    inflow += amt
                else:
                    outflow += amt
                    if item.flexible and not self.ledger:
                        flexible_out.append((k, amt))
            # 4. cash, credit limit: cut flexible categories first (up to 100 %), the rest is unfunded
            deficit = np.maximum(self.floor - (cash + inflow - outflow), 0.0)
            unfunded = np.zeros(N)
            if deficit.any():
                flex_total = sum((a for _, a in flexible_out), np.zeros(N))
                cut = np.where(flex_total > 0, np.minimum(deficit / np.where(flex_total > 0, flex_total, 1.0), 1.0),
                               0.0)
                for k, amt in flexible_out:
                    means[k, t] = float((amt * (1.0 - cut)).mean())
                outflow = outflow - cut * flex_total
                unfunded = np.maximum(deficit - cut * flex_total, 0.0)
            cash = cash + inflow - outflow + unfunded
            months_limit += unfunded > 0
            unfunded_total += unfunded
            # 5. saving
            saving = np.where(cash > buffer + saving_amount, saving_amount, 0.0) if saving_amount > 0 else np.zeros(N)
            cash = cash - saving
            # 6. interest (cash); debts follow their deterministic schedule
            interest = np.zeros(N) if self.ledger else np.where(cash < 0, cash * r_neg, cash * r_pos)
            cash = cash + interest
            # 7. investments
            if self.ledger:
                ret = np.zeros(N)
            elif "macro" in self.freeze:
                ret = np.full(N, m.return_mean / 12.0)
            else:
                ret = m.return_mean / 12.0 - m.return_sd ** 2 / 24.0 + m.return_sd / math.sqrt(12.0) * ret_z
            inv = (inv + saving) * np.exp(ret)
            ret_sum += ret
            # 8. record
            months_neg += cash < 0
            for key, arr in (("cash", cash), ("inv", inv), ("inflow", inflow), ("outflow", outflow),
                             ("saving", saving), ("interest", interest), ("unfunded", unfunded)):
                out[key][:, t] = arr
            means[len(items), t] = float(saving.mean())
            means[len(items) + 1, t] = float(np.maximum(interest, 0).mean())
            means[len(items) + 2, t] = float(-np.minimum(interest, 0).mean())
            means[len(items) + 3, t] = float(unfunded.mean())
        tallies = {
            "months_unemployed": emp.months_unemployed, "job_loss_occurred": emp.job_loss_occurred,
            "unexpected_total_chf": shock_total, "avg_inflation": self.p.inflation.mean(axis=1),
            "avg_investment_return": ret_sum / T * 12.0, "months_cash_negative": months_neg,
            "months_at_credit_limit": months_limit, "unfunded_total_chf": unfunded_total,
            **{f"salary_z:{slot}": z for slot, z in self.p.salary_z.items()},
        }
        capped = self.captured / self.occurred if self.occurred > 0 else 0.0
        return StepResult(out["cash"], out["inv"], self.P, out["inflow"], out["outflow"], out["saving"],
                          out["interest"], out["unfunded"], ids, means, tallies, capped)

    def _item_amount(self, item: Item, t: int, eps, ev, states: dict[str, GroupMonth], salary_gross,
                     sal_noise, flex, gross=None) -> np.ndarray:
        kind = item.kind
        if kind == "benefit":
            gm = states.get(item.item_id.split(":", 1)[1])
            return gm.benefit if gm is not None else np.zeros(self.N)
        if kind == "salary":
            gross = salary_gross.get(item.item_id)
            if gross is None:
                gross = self.salary_gross(item, t)
            if sal_noise:
                gross = gross * np.maximum(0.0, 1.0 + self.cv * sal_noise[item.salary.slot])
            amt = self.salary_net(item, t, gross) * item.mult[t]
        elif kind in ("fixed", "schedule", "debt"):
            amt = np.full(self.N, item.amounts[t] * item.mult[t]) * self._index(item, t)
        elif kind == "profile_event":
            u, z = ev[item.category]
            amt = self._event_amount(item, t, u, z) * item.mult[t] * self._index(item, t)
        else:  # profile_stream, context_stream
            amt = self._stream_amount(item, t, eps[item.category]) * item.mult[t] * self._index(item, t)
        if item.group == "current" and gross is not None:
            amt = amt * self._relocation_ratio(item.group, t, gross)
        if item.habit and item.category in self.life:
            amt = amt * self.life[item.category]
        if item.category in self.planned_now:
            amt = amt * self.planned_now[item.category]
        if flex is not None and item.flexible:
            amt = amt * flex
        gm = states.get(item.group) if item.group else None
        if gm is not None:
            amt = amt * gm.weight
        return amt
