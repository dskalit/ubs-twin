"""The monthly step (plan 03 §7.7). Order of operations in month ``t`` (tests rely on it):

1. apply the timeline for ``t`` (items active, context);
2. employment process (§7.5);
3. income items -> ``inflow_t``; cost items (flexibility from ``cash_{t-1}``) -> ``outflow_t``;
   debt payments are cost items;
4. ``cash += inflow − outflow``, never below the credit-limit floor: flexible items are cut first, the rest is
   ``unfunded`` (interest-free funding gap);
5. saving: if ``cash > emergency_buffer + saving_amount`` move ``saving_amount`` to investments;
6. interest: ``cash < 0``: overdraft rate; ``cash > 0``: savings rate; debts accrue interest;
7. investments ``· exp(ret_t)``; home value ``· P_t / P_{t−1}`` (``buy_home``);
8. record balances and tallies.

Accounting identity (every path, every month): ``cash_t − cash_{t−1} = inflow_t − outflow_t + unfunded_t − saving_t + interest_t``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from fintwin.engine.config import carryover_factor, load_engine_config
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
    home: np.ndarray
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
            return self.P[:, t] / self.P[:, item.index_base_t] if item.index_base_t else self.P[:, t]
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
                factor = carryover_factor(par.mu / item.ref_asof, item.category, self.factor_clip)
            rel = np.where(par.mu > 1e-9, par.sigma / np.maximum(par.mu, 1e-9), 0.0)
            return np.maximum(0.0, ref * factor * (1.0 + e * rel))
        return np.maximum(0.0, par.mu + par.sigma * e)

    def _relocation_ratio(self, group_id: str, t: int, gross: dict[str, np.ndarray]) -> np.ndarray | float:
        """``net_pay(G_p, current canton, workload) / net_pay(G_p, as_of canton, as_of workload)`` for the
        profile's current job after a move (plan 03 §4.3) or a workload change (§4.6); 1 otherwise.
        ``gross`` already carries the workload factor."""
        g = self._groups.get(group_id)
        if g is None or group_id not in gross:
            return 1.0
        moved = g.relocated is not None and bool(g.relocated[t])
        wf = float(g.workload_factor[t]) if g.workload_factor is not None else 1.0
        if not moved and wf == 1.0:
            return 1.0
        pay = g.netpays[g.netpay_idx[t]]
        base = g.base_netpays[g.base_idx[t]] if moved else pay
        w = self.W[:, t]
        return pay.net_annual(gross[group_id], w) / np.maximum(base.net_annual(gross[group_id] / wf, w), 1.0)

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
    def _monthly_income(self, item: Item, t: int) -> np.ndarray | float:
        """Expected monthly amount of an income item at start-month wages (profile streams and events,
        events prorated over the year), for the lifestyle ratio."""
        if item.kind == "profile_stream":
            return self.p.stream[item.category].mu * item.mult[t]
        if item.kind == "profile_event":
            par = self.p.event[item.category]
            return par.p * np.exp(par.mu + 0.5 * par.sbar ** 2) * len(par.eligible) / 12.0 * item.mult[t]
        if item.kind in ("fixed", "schedule"):
            return item.amounts[t] * item.mult[t]
        return 0.0

    def _profile_income(self) -> np.ndarray:
        """μ_p of the person's total income per month: all income streams plus events prorated (plan 03 §7.4)."""
        total = np.zeros(self.N)
        for cat in self.profile.categories:
            if cat.class_ != "income":
                continue
            if cat.category in self.p.stream:
                total = total + self.p.stream[cat.category].mu
            elif cat.category in self.p.event:
                par = self.p.event[cat.category]
                total = total + par.p * np.exp(par.mu + 0.5 * par.sbar ** 2) * len(par.eligible) / 12.0
        return total

    def _start_month_changes(self, t: int) -> None:
        pref = self.profile.preferences.lifestyle_multiplier
        for lc in self.tl.lifestyle:
            if lc.from_t != t:
                continue
            item = self.tl.items[lc.salary_item]
            net = self.salary_net(item, t, self.salary_gross(item, t)) / self.W[:, t]  # at start-month wages
            for other in self.tl.items.values():
                if other.class_ == "income" and other.item_id != item.item_id and other.active[t]:
                    net = net + self._monthly_income(other, t)
            mu_total = self._profile_income()
            ratio = np.where(mu_total > 1.0, net / np.maximum(mu_total, 1.0), self.ratio_clip[1])
            ratio = np.clip(ratio, *self.ratio_clip)
            self.ratio_log.append((t, float(ratio.mean()), lc.event_id))
            for cat, eps in self.tl.elasticities.items():
                self.life[cat] = ratio ** (eps * pref)
        for spec in self.tl.planned:
            if spec.from_t == t:
                mult = self.p.planned[spec.index]
                self.planned_now[spec.category] = self.planned_now.get(spec.category, 1.0) * mult

    # -- the run ------------------------------------------------------------------------------------
    def run(self) -> StepResult:
        self._prepare()
        for t in range(self.T):
            self._start_month_changes(t)
            if self.home is not None and t == self.home.start_t:
                self.home_cash_start = self.cash.copy()  # before this month's flows, incl. the down payment
            gross, salary_gross, states = self._employment(t)
            inflow, outflow, flexible_out = self._items(t, gross, salary_gross, states)
            outflow, unfunded = self._credit_limit(t, inflow, outflow, flexible_out)
            self.cash = self.cash + inflow - outflow + unfunded
            self.months_limit += unfunded > 0
            self.unfunded_total += unfunded
            saving = self._saving(t)
            interest = self._interest()
            self._invest(saving, t)
            self._home(t)
            self._record(t, inflow, outflow, saving, interest, unfunded)
        return self._finish()

    def _prepare(self) -> None:
        tl, N, T = self.tl, self.N, self.T
        prefs = self.profile.preferences
        m = tl.macro
        self.items = list(tl.items.values())
        self.ids = [i.item_id for i in self.items] + ["saving", "interest", "overdraft_interest", "unfunded"]
        self.means = np.zeros((len(self.ids), T))
        self.noise = {c: self.factory.monthly(f"noise/{c}") for c in self.p.stream}
        self.event_streams = {c: self.factory.monthly(f"events/{c}") for c in self.p.event}
        self.returns = self.factory.monthly("macro/returns")
        self.salary_noise = {i.salary.slot: self.factory.monthly(f"noise/salary_{i.salary.slot}")
                             for i in self.items if i.salary is not None}
        rules = next((g.rules for g in tl.groups if g.rules is not None), None)
        self.emp = EmploymentRuntime(tl.groups, T, N, self.factory.monthly, frozen=self.frozen_shocks,
                                     enabled=not self.ledger, initial_insured=tl.initial_insured,
                                     framework_months=rules.framework_months if rules else 24)
        self.cash = np.full(N, self.profile.state.cash_chf, dtype=float)
        self.inv = np.full(N, self.profile.state.investments_chf, dtype=float)
        self.out = {k: np.zeros((N, T)) for k in ("cash", "inv", "home", "inflow", "outflow", "saving", "interest",
                                                  "unfunded")}
        self.shock_total, self.months_neg = np.zeros(N), np.zeros(N)
        self.months_limit, self.unfunded_total, self.ret_sum = np.zeros(N), np.zeros(N), np.zeros(N)
        self.gross_base: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        self.mult_log: dict[tuple[str, str], np.ndarray] = {}
        self.ratio_log: list[tuple[int, float, str]] = []
        self.r_pos = (1.0 + m.savings_rate) ** (1.0 / 12.0) - 1.0
        self.r_neg = (1.0 + m.overdraft_rate) ** (1.0 / 12.0) - 1.0
        self.saving_t = np.zeros(T) if self.ledger else tl.invest.saving
        self.home = tl.home
        self.home_value = np.zeros(N)
        self.home_cash_start = np.zeros(N)
        self.gross_income = np.zeros(T)  # annual gross income of the household in month t (mean over paths)
        self.buffer = prefs.emergency_buffer_chf
        self.flex_cut = prefs.spending_flexibility_pct / 100.0

    def _log(self, item_id: str, kind: str, t: int, factor) -> None:
        """Record the mean over paths of a multiplier that differs from 1 (for the expected path's trace)."""
        value = float(np.mean(factor))
        if abs(value - 1.0) < 1e-12 and (item_id, kind) not in self.mult_log:
            return
        self.mult_log.setdefault((item_id, kind), np.ones(self.T))[t] = value

    def _employment(self, t: int):
        """Step 2: gross pay of every active job group, then the employment process."""
        gross: dict[str, np.ndarray] = {}
        salary_gross: dict[str, np.ndarray] = {}
        for g in self.tl.groups:
            if not g.active[t]:
                continue
            if g.salary_item is not None:
                item = self.tl.items[g.salary_item]
                gross[g.group_id] = salary_gross[item.item_id] = self.salary_gross(item, t)
                continue
            if g.group_id not in self.gross_base:
                mu = self.p.stream[g.base_item].mu * self.W[:, t]
                base = g.base_netpays[g.base_idx[t]] if g.base_netpays else g.netpays[g.netpay_idx[t]]
                self.gross_base[g.group_id] = (base.gross_from_net(mu, self.W[:, t]), self.W[:, t])
            base_gross, w0 = self.gross_base[g.group_id]
            gross[g.group_id] = base_gross * self.W[:, t] / w0
            if g.workload_factor is not None:
                gross[g.group_id] = gross[g.group_id] * g.workload_factor[t]
        return gross, salary_gross, self.emp.month(t, gross, self.W[:, t])

    def _items(self, t: int, gross, salary_gross, states):
        """Step 3: income items to ``inflow``, cost items to ``outflow``; returns the flexible cost items."""
        eps = {c: s.normal() for c, s in self.noise.items()}
        ev = {c: (s.uniform(), s.normal()) for c, s in self.event_streams.items()}
        ret_z = self.returns.normal()
        self._ret_z = ret_z
        sal_noise = {k: s.normal() for k, s in self.salary_noise.items()} if self.cv > 0 else {}
        flex = (np.where(self.cash < self.buffer, 1.0 - self.flex_cut, 1.0)
                if (self.flex_cut > 0 and not self.ledger) else None)
        inflow, outflow = np.zeros(self.N), np.zeros(self.N)
        flexible_out: list[tuple[int, np.ndarray]] = []
        self._protected = np.zeros(self.N)
        other_income = np.zeros(self.N)
        for k, item in enumerate(self.items):
            if not item.active[t] or (self.ledger and item.kind == "debt"):
                continue
            amt = self._item_amount(item, t, eps, ev, states, salary_gross, sal_noise, flex, gross)
            self.means[k, t] = float(amt.mean())
            if item.class_ == "shock":
                self.shock_total += amt
            if item.direction == "in":
                inflow += amt
                if self.home is not None and item.kind in ("profile_stream", "context_stream", "fixed") \
                        and item.group not in gross:
                    other_income = other_income + 12.0 * amt  # income that is not a job: net = gross (stated)
            else:
                outflow += amt
                if item.no_cut:
                    self._protected += amt
                if item.flexible and not self.ledger:
                    flexible_out.append((k, amt))
        if self.home is not None:
            self.gross_income[t] = float((sum(gross.values(), np.zeros(self.N)) + other_income).mean())
        return inflow, outflow, flexible_out

    def _credit_limit(self, t: int, inflow, outflow, flexible_out):
        """Step 4: cash never goes below the floor; flexible items are cut first (up to 100 %), the rest is
        unfunded (plan 03 §7.7). Returns the new ``outflow`` and ``unfunded``."""
        deficit = np.maximum(self.floor - (self.cash + inflow - outflow), 0.0)
        unfunded = np.zeros(self.N)
        if not deficit.any():
            return outflow, unfunded
        flex_total = sum((a for _, a in flexible_out), np.zeros(self.N))
        # a deficit caused by a protected item (the down payment of a home) is not made up by skipping groceries
        cuttable = np.maximum(self.floor - (self.cash + inflow - (outflow - self._protected)), 0.0)
        cut = np.where(flex_total > 0, np.minimum(cuttable / np.where(flex_total > 0, flex_total, 1.0), 1.0), 0.0)
        for k, amt in flexible_out:
            self.means[k, t] = float((amt * (1.0 - cut)).mean())
            self._log(self.items[k].item_id, "credit_cut", t, 1.0 - cut)
        return outflow - cut * flex_total, np.maximum(deficit - cut * flex_total, 0.0)

    def _saving(self, t: int) -> np.ndarray:
        """Step 5: move the monthly saving to investments when cash exceeds buffer + saving."""
        amount = self.saving_t[t]
        if amount <= 0:
            return np.zeros(self.N)
        saving = np.where(self.cash > self.buffer + amount, amount, 0.0)
        self.cash = self.cash - saving
        return saving

    def _interest(self) -> np.ndarray:
        """Step 6: overdraft rate on negative cash, savings rate on positive cash (debts follow their schedule)."""
        if self.ledger:
            return np.zeros(self.N)
        interest = np.where(self.cash < 0, self.cash * self.r_neg, self.cash * self.r_pos)
        self.cash = self.cash + interest
        return interest

    def _invest(self, saving: np.ndarray, t: int) -> None:
        """Step 7: investments grow with the monthly log return (mean and sd of the portfolio of month ``t``)."""
        mean, sd = self.tl.invest.return_mean[t], self.tl.invest.return_sd[t]
        if self.ledger:
            ret = np.zeros(self.N)
        elif "macro" in self.freeze:
            ret = np.full(self.N, mean / 12.0)
        else:
            ret = mean / 12.0 - sd ** 2 / 24.0 + sd / math.sqrt(12.0) * self._ret_z
        self.inv = (self.inv + saving) * np.exp(ret)
        self.ret_sum += ret

    def _home(self, t: int) -> None:
        """Step 7 (P2): the home is worth its price in the purchase month, then follows the price index."""
        if self.home is None or t < self.home.start_t:
            return
        if t == self.home.start_t:
            self.home_value = np.full(self.N, self.home.price)
        else:
            self.home_value = self.home_value * self.P[:, t] / self.P[:, t - 1]

    def _record(self, t: int, inflow, outflow, saving, interest, unfunded) -> None:
        """Step 8: record balances, flows and tallies."""
        self.months_neg += self.cash < 0
        for key, arr in (("cash", self.cash), ("inv", self.inv), ("home", self.home_value), ("inflow", inflow),
                         ("outflow", outflow), ("saving", saving), ("interest", interest),
                         ("unfunded", unfunded)):
            self.out[key][:, t] = arr
        n = len(self.items)
        self.means[n, t] = float(saving.mean())
        self.means[n + 1, t] = float(np.maximum(interest, 0).mean())
        self.means[n + 2, t] = float(-np.minimum(interest, 0).mean())
        self.means[n + 3, t] = float(unfunded.mean())

    def _finish(self) -> StepResult:
        out, T = self.out, self.T
        tallies = {
            "months_unemployed": self.emp.months_unemployed, "job_loss_occurred": self.emp.job_loss_occurred,
            "unexpected_total_chf": self.shock_total, "avg_inflation": self.p.inflation.mean(axis=1),
            "avg_investment_return": self.ret_sum / T * 12.0, "months_cash_negative": self.months_neg,
            "months_at_credit_limit": self.months_limit, "unfunded_total_chf": self.unfunded_total,
            **{f"salary_z:{slot}": z for slot, z in self.p.salary_z.items()},
        }
        capped = self.captured / self.occurred if self.occurred > 0 else 0.0
        extra = {"multipliers": self.mult_log, "lifestyle_ratio": self.ratio_log}
        if self.home is not None:
            extra.update(gross_income=self.gross_income, home_cash_start=self.home_cash_start)
        return StepResult(out["cash"], out["inv"], out["home"], self.P, out["inflow"], out["outflow"], out["saving"],
                          out["interest"], out["unfunded"], self.ids, self.means, tallies, capped,
                          extra=extra)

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
            self._log(item.item_id, "lifestyle", t, self.life[item.category])
        if item.category in self.planned_now:
            amt = amt * self.planned_now[item.category]
        if flex is not None and item.flexible:
            amt = amt * flex
            self._log(item.item_id, "flex", t, flex)
        gm = states.get(item.group) if item.group else None
        if gm is not None:
            amt = amt * gm.weight
        return amt
