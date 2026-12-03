"""Employment, job loss and unemployment benefits (plan 03 §7.5).

Compile part (``build_groups``): which sources of employment income are exposed to job loss and with which
monthly hazard (regional and age relative risks). Run part (``EmploymentRuntime``): the per-path process in
month order, or, with the ``shocks`` group frozen, the expected-unemployment formula
``u_{t+1} = u_t (1 − 1/D) + (1 − u_t) h``, ``u_0 = 0``.

Timing: a job lost at the end of month ``t`` makes the person unemployed from month ``t + 1`` (so that
``u_0 = 0`` and the Monte Carlo mean equals the formula). Benefits need ``≥ alv_min_contribution_months``
insured months in the last ``alv_framework_period_months`` and last at most ``max_benefit_months`` (AVIG
Art. 27; the 520-day rule for age 55+ is not modelled). A person returns to the same salary position
afterwards (simplification, stated).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from fintwin.engine.items import BenefitRules, JobGroup
from fintwin.engine.netpay import NetPay, bvg_band, build_netpay, household_kind
from fintwin.engine.streams import MonthlyStream
from fintwin.engine.trace import FORMULAS, TraceInput, TraceLayer, ref_input
from fintwin.reference.catalog import GeoKey

if TYPE_CHECKING:  # pragma: no cover
    from fintwin.engine.context import Context
    from fintwin.engine.timeline import TimelineBuilder

CURRENT = "current"


# --------------------------------------------------------------------------------------------
# compile part
# --------------------------------------------------------------------------------------------

def labour_band(age: int, bands: list) -> str:
    """Age band of the labour_market table (its own bands); ``all`` above the last band."""
    for lo, hi, label in bands:
        if lo <= age <= hi:
            return label
    return "all"


def benefit_rules(b: TimelineBuilder) -> BenefitRules | None:
    """Unemployment-insurance rules (plan 02 §5.10); None (no benefits, warning) if one is missing."""
    canton = b.profile.context.canton
    ids = ("alv_replacement_rate_standard", "alv_replacement_rate_with_dependants",
           "alv_low_income_threshold_monthly", "alv_min_contribution_months", "alv_framework_period_months",
           "alv_contribution_months_standard", "alv_max_benefit_months_standard", "alv_max_benefit_months_short",
           "alv_max_benefit_months_under_25")
    refs = {i: b.refs.rule(i, canton, b.start_month[:4]) for i in ids}
    if any(r is None for r in refs.values()):
        b.warn("REFERENCE_MISSING", "unemployment-insurance rules incomplete; no benefits are modelled")
        return None
    ceiling = b.refs.lookup("social_contributions", "ceiling_chf_year", "value",
                            {"contribution": "alv", "age_band": "all"}, period=b.start_month[:4])
    return BenefitRules(
        replacement_standard=refs[ids[0]].value, replacement_dependants=refs[ids[1]].value,
        low_income_threshold_monthly=refs[ids[2]].value, min_contribution_months=refs[ids[3]].value,
        framework_months=int(refs[ids[4]].value), contribution_months_standard=refs[ids[5]].value,
        max_months_standard=refs[ids[6]].value, max_months_short=refs[ids[7]].value,
        max_months_under_25=refs[ids[8]].value, alv_ceiling=ceiling.value if ceiling else float("inf"),
        inputs=tuple(ref_input(i.replace("alv_", "ALV ").replace("_", " "), r) for i, r in refs.items()),
    )


def _hazard(b: TimelineBuilder, contexts: list[Context], active: np.ndarray
            ) -> tuple[np.ndarray, float, tuple[TraceInput, ...]]:
    """Monthly job-loss hazard per month (0 where inactive), mean duration, and trace inputs."""
    cfg = b.cfg
    lo, hi = cfg["relative_risk_clip"]
    bands = cfg["labour_age_bands"]
    ch = GeoKey("country", "CH")
    swiss = b.refs.lookup("labour_market", "unemployment_rate", ("rate", "value"), {"age_band": "all"}, geo=ch,
                         drop=("age_band",))
    dur = b.refs.lookup("labour_market", "mean_unemployment_duration", ("mean", "value"), {"age_band": "all"}, geo=ch,
                         drop=("age_band",))
    cache: dict[tuple[str, str], tuple[float, list[TraceInput]]] = {}
    out = np.zeros(b.T)
    seen: list[TraceInput] = []
    for t in range(b.T):
        if not active[t]:
            continue
        key = (contexts[t].canton, labour_band(contexts[t].age, bands))
        if key not in cache:
            cache[key] = _hazard_for(b, key, swiss, (lo, hi))
            seen.extend(cache[key][1])
        out[t] = cache[key][0]
    mean_d = dur.value if dur is not None else 4.0
    inputs = tuple(dict.fromkeys(seen)) + ((ref_input("mean unemployment duration", dur),) if dur is not None else ())
    return out, mean_d, inputs


def _hazard_for(b: TimelineBuilder, key: tuple[str, str], swiss, clip: tuple[float, float]
                ) -> tuple[float, list[TraceInput]]:
    canton, band = key
    haz = b.refs.lookup("labour_market", "monthly_job_loss_hazard", ("rate", "value"), {"age_band": band},
                        geo=GeoKey("canton", canton), drop=("age_band",))
    if haz is None:
        return 0.0, []
    inputs = [ref_input(f"monthly job-loss hazard (age band {band})", haz)]
    rr_c = rr_a = 1.0
    if swiss is not None and swiss.value > 0:
        u_c = b.refs.lookup("labour_market", "unemployment_rate", ("rate", "value"), {"age_band": "all"},
                            geo=GeoKey("canton", canton), drop=("age_band",))
        u_a = b.refs.lookup("labour_market", "unemployment_rate", ("rate", "value"), {"age_band": band},
                            geo=GeoKey("country", "CH"), drop=("age_band",))
        if u_c is not None:
            rr_c = float(np.clip(u_c.value / swiss.value, *clip))
            inputs.append(ref_input(f"unemployment in {canton} relative to Switzerland", u_c, value=rr_c,
                                    unit="ratio"))
        if u_a is not None and band != "all":
            rr_a = float(np.clip(u_a.value / swiss.value, *clip))
            inputs.append(ref_input(f"unemployment in age band {band} relative to Switzerland", u_a,
                                    value=rr_a, unit="ratio"))
    return haz.value * rr_c * rr_a, inputs


def _netpay_for_group(b: TimelineBuilder, contexts: list[Context], active: np.ndarray,
                      canton: str | None = None) -> tuple[list[NetPay], np.ndarray]:
    """Net-pay functions per month; ``canton`` forces one canton (the as_of canton of the current job)."""
    cache: dict[tuple, int] = {}
    netpays: list[NetPay] = []
    idx = np.zeros(b.T, dtype=int)
    for t in range(b.T):
        if not active[t]:
            continue
        c = contexts[t]
        key = (canton or c.canton, household_kind(c.adults, c.children), bvg_band(c.age), int(b.months[t][:4]))
        if key not in cache:
            cache[key] = len(netpays)
            netpays.append(build_netpay(b.refs, key[0], key[1], c.age, b.months[t], b.start_month))
        idx[t] = cache[key]
    return netpays, idx


def _relocation(b: TimelineBuilder, contexts: list[Context], active: np.ndarray, netpays: list[NetPay],
                idx: np.ndarray) -> dict | None:
    """After a move the pay of the profile's current job changes by the net-pay ratio of the two cantons
    (same gross): net pay of the new canton ÷ net pay of the as_of canton. Returns the JobGroup fields and
    adds a trace layer on the job's income items; None if the person never leaves the as_of canton."""
    home = b.profile.context.canton
    moved = np.array([active[t] and contexts[t].canton != home for t in range(b.T)])
    if not moved.any():
        return None
    base_netpays, base_idx = _netpay_for_group(b, contexts, active, home)
    t = 0
    while t < b.T:
        if not moved[t]:
            t += 1
            continue
        end = t + 1
        while end < b.T and moved[end] and contexts[end].canton == contexts[t].canton:
            end += 1
        new = netpays[idx[t]]
        inputs = tuple(dict.fromkeys(base_netpays[base_idx[t]].inputs + new.inputs))
        formula = (f" × net pay in {contexts[t].canton} ÷ net pay in {home} for the same gross salary "
                   "(income tax and contributions of the new canton)")
        for item in b.items.values():
            if item.group == CURRENT and item.salary is None and item.kind in ("profile_stream", "profile_event"):
                item.layers.append(TraceLayer("extra", t, end, formula, inputs))
        t = end
    return {"base_netpays": base_netpays, "base_idx": base_idx, "relocated": moved}


def build_groups(b: TimelineBuilder, contexts: list[Context]) -> tuple[list[JobGroup], bool]:
    """Job groups of the branch and whether the person starts with a full insurance history."""
    employed = np.array([c.employment_mode == "employed" for c in contexts])
    doctoral = np.array([c.employment_mode == "doctoral" for c in contexts])
    status = b.profile.context.employment.status
    initial = status in b.cfg["job_loss_statuses"]
    rules = benefit_rules(b)
    groups: list[JobGroup] = []
    candidates: list[tuple[str, np.ndarray, list[str], str | None, str | None]] = []
    inc = b.items.get("income_main")
    if initial and inc is not None:
        members = [i.item_id for i in b.items.values() if i.group == "current"]
        candidates.append((CURRENT, inc.active & employed, members, "income_main", None))
    for item in list(b.items.values()):
        if item.salary is not None:
            mask = employed | doctoral if item.salary.fixed_term else employed
            candidates.append((item.salary.slot, item.active & mask, [item.item_id], None, item.item_id))
    for gid, active, members, base, salary_item in candidates:
        if not active.any():
            continue
        fixed_term = salary_item is not None and b.items[salary_item].salary.fixed_term
        if fixed_term:  # fixed-term doctoral contract: it ends at its end date, it is not lost (plan 07 A)
            hazard, mean_d, inputs = np.zeros(b.T), 4.0, ()
        else:
            hazard, mean_d, inputs = _hazard(b, contexts, active)
        netpays, idx = (_netpay_for_group(b, contexts, active) if salary_item is None else
                        (b.items[salary_item].salary.netpays, b.items[salary_item].salary.netpay_idx))
        relocation = _relocation(b, contexts, active, netpays, idx) if gid == CURRENT else None
        groups.append(JobGroup(
            group_id=gid, active=active, hazard=hazard, mean_duration=mean_d, income_items=members,
            netpays=netpays, netpay_idx=idx, age=np.array([c.age for c in contexts]),
            children=np.array([c.children for c in contexts]), rules=rules, base_item=base,
            salary_item=salary_item, initially_insured=initial and gid == CURRENT, inputs=inputs,
            start_t=int(np.argmax(active)), fixed_term=fixed_term,
            workload_factor=b.workload_factor if gid == CURRENT and (b.workload_factor != 1.0).any() else None,
            **(relocation or {}),
        ))
        _add_group_traces(b, groups[-1])
    return groups, initial


def _add_group_traces(b: TimelineBuilder, g: JobGroup) -> None:
    """Benefit item and the 'expected share unemployed' layer on the group's income items (none for a
    fixed-term contract, which has no job-loss process)."""
    if g.fixed_term:
        return
    for iid in g.income_items:
        item = b.items.get(iid)
        if item is not None:
            item.layers.append(TraceLayer("extra", 0, b.T, " × (1 − share of months unemployed)", g.inputs))
    if g.rules is None:
        return
    item = b.new_item(f"benefit:{g.group_id}", "Unemployment benefit", "income", "in", "benefit", group=None)
    item.active[:] = g.active
    item.layers.append(TraceLayer("base", 0, b.T, FORMULAS["benefit"], g.rules.inputs + g.inputs))
    b.items[item.item_id] = item


# --------------------------------------------------------------------------------------------
# run part
# --------------------------------------------------------------------------------------------

def expected_unemployment_share(hazard: np.ndarray, active: np.ndarray, mean_duration: float) -> np.ndarray:
    """Share unemployed in each month: ``u_{t+1} = u_t (1 − 1/D) + (1 − u_t) h_t``, ``u = 0`` when inactive and
    in the first active month (plan 03 §7.5)."""
    u = np.zeros(len(hazard))
    cur = 0.0
    stay = 1.0 - 1.0 / max(mean_duration, 1.0)
    for t in range(len(hazard)):
        if not active[t]:
            cur = 0.0
            continue
        u[t] = cur
        cur = cur * stay + (1.0 - cur) * hazard[t]
    return u


@dataclass
class GroupMonth:
    """Result of one month for one group: ``weight`` multiplies its income items (1 employed, 0 unemployed;
    expected value 1 − u when frozen) and ``benefit`` is the benefit paid (CHF/month)."""

    weight: np.ndarray
    benefit: np.ndarray


@dataclass
class _GroupState:
    left: np.ndarray
    benefit: np.ndarray
    eligible: np.ndarray
    max_months: np.ndarray
    lost: np.ndarray
    hazard_stream: MonthlyStream | None
    expected_u: np.ndarray | None = None


class EmploymentRuntime:
    """Per-path job-loss process of all groups of a branch (shared insurance history of the person)."""

    def __init__(self, groups: list[JobGroup], T: int, n_paths: int, make_stream, *, frozen: bool,
                 enabled: bool, initial_insured: bool, framework_months: int = 24) -> None:
        self.groups = groups
        self.N, self.T = n_paths, T
        self.frozen, self.enabled = frozen, enabled
        k = max(framework_months, 1)
        self.ring = np.full((k, n_paths), initial_insured, dtype=bool)
        self.ptr = 0
        self.used = np.zeros(n_paths)
        self.months_unemployed = np.zeros(n_paths)
        self.job_loss_occurred = np.zeros(n_paths)
        self.state: dict[str, _GroupState] = {}
        union = np.zeros(T, dtype=bool)
        for g in groups:
            union |= g.active
        self._union = union
        self._initially_insured = initial_insured
        self._cohorts: dict[str, _Cohorts] = {}
        for g in groups:
            self.state[g.group_id] = _GroupState(
                left=np.zeros(n_paths), benefit=np.zeros(n_paths), eligible=np.zeros(n_paths, dtype=bool),
                max_months=np.zeros(n_paths), lost=np.zeros(n_paths, dtype=bool),
                hazard_stream=make_stream(f"jobloss/{g.group_id}"),
                expected_u=expected_unemployment_share(g.hazard, g.active, g.mean_duration) if frozen else None,
            )

    # -- benefit level ------------------------------------------------------------------------------
    @staticmethod
    def benefit_monthly(g: JobGroup, t: int, gross: np.ndarray, wage_index: np.ndarray) -> np.ndarray:
        """``replacement × min(G, ceiling)/12 × (1 − tax rate)`` for annual gross ``gross`` in month ``t``."""
        r = g.rules
        if r is None or not g.netpays:
            return np.zeros_like(gross)
        pay = g.netpays[g.netpay_idx[t]]
        monthly = np.minimum(gross, pay.limit("alv_ceiling", wage_index)) / 12.0
        repl = np.where((g.children[t] > 0) | (monthly <= r.low_income_threshold_monthly),
                        r.replacement_dependants, r.replacement_standard)
        rate = pay.tax_rate(gross, wage_index)
        return repl * monthly * (1.0 - rate)

    # -- one month ----------------------------------------------------------------------------------
    def month(self, t: int, gross: dict[str, np.ndarray], wage_index: np.ndarray) -> dict[str, GroupMonth]:
        """Advance every group by one month; ``gross`` has annual gross per active group (N,)."""
        out: dict[str, GroupMonth] = {}
        draws = {}
        for g in self.groups:  # streams advance every month, active or not
            st = self.state[g.group_id]
            draws[g.group_id] = (st.hazard_stream.uniform(), st.hazard_stream.uniform())
        if not self.enabled:
            return out
        if self.frozen:
            return self._month_frozen(t, gross, wage_index)
        employed_any = np.zeros(self.N, dtype=bool)
        phase1: dict[str, np.ndarray] = {}
        for g in self.groups:
            st = self.state[g.group_id]
            if not g.active[t]:
                st.left[:] = 0.0
                continue
            if t == g.start_t and g.group_id != CURRENT:
                self.used[:] = 0.0
            unemployed = st.left > 0
            paid = unemployed & st.eligible & (self.used < st.max_months)
            self.used += paid
            self.months_unemployed += unemployed
            phase1[g.group_id] = ~unemployed
            employed_any |= ~unemployed
            out[g.group_id] = GroupMonth((~unemployed).astype(float), np.where(paid, st.benefit, 0.0))
        self.ring[self.ptr] = employed_any
        self.ptr = (self.ptr + 1) % self.ring.shape[0]
        for g in self.groups:
            if g.group_id in phase1:
                self._losses(g, t, phase1[g.group_id], gross[g.group_id], wage_index, *draws[g.group_id])
        return out

    def _losses(self, g: JobGroup, t: int, employed_now: np.ndarray, gross: np.ndarray,
                wage_index: np.ndarray, uh: np.ndarray, ud: np.ndarray) -> None:
        st, r = self.state[g.group_id], g.rules
        lose = employed_now & (uh < g.hazard[t])
        p = 1.0 / max(g.mean_duration, 1.0)
        dur = np.maximum(1.0, np.ceil(np.log1p(-ud) / np.log1p(-p))) if p < 1.0 else np.ones(self.N)
        st.left = np.where(employed_now, np.where(lose, dur, 0.0), st.left - 1.0)
        if lose.any() and r is not None:
            insured = self.ring.sum(axis=0)
            st.eligible = np.where(lose, insured >= r.min_contribution_months, st.eligible)
            max_m = np.where(g.age[t] < 25, r.max_months_under_25,
                             np.where(insured >= r.contribution_months_standard, r.max_months_standard,
                                      r.max_months_short))
            st.max_months = np.where(lose, max_m, st.max_months)
            st.benefit = np.where(lose, self.benefit_monthly(g, t, gross, wage_index), st.benefit)
        st.lost |= lose
        self.job_loss_occurred = np.maximum(self.job_loss_occurred, lose.astype(float))

    def _month_frozen(self, t: int, gross: dict[str, np.ndarray], wage_index: np.ndarray
                      ) -> dict[str, GroupMonth]:
        """Expected-value month (shocks frozen): income weight ``1 − u_t`` and the cohort-based expected benefit."""
        out: dict[str, GroupMonth] = {}
        for g in self.groups:
            if not g.active[t]:
                continue
            u = float(self.state[g.group_id].expected_u[t])
            level = self.benefit_monthly(g, t, gross[g.group_id], wage_index)
            out[g.group_id] = GroupMonth(np.full(self.N, 1.0 - u), self._expected_benefit(g, t, level))
            self.months_unemployed += u
            self.job_loss_occurred = 1.0 - (1.0 - self.job_loss_occurred) * (1.0 - g.hazard[t])
        return out

    def _insured_months(self, t: int) -> int:
        """Insured months in the framework window ending in month ``t`` (employed months, plus the assumed
        full history of a person who starts insured)."""
        k = self.ring.shape[0]
        history = max(0, k - (t + 1)) if self._initially_insured else 0
        return int(self._union[max(0, t - k + 1):t + 1].sum()) + history

    def _expected_benefit(self, g: JobGroup, t: int, level: np.ndarray) -> np.ndarray:
        """Expected benefit paid in month ``t`` (plan 03 §7.5): the sum over loss cohorts ``k < t``: mass
        ``(1 − u_k) h_k`` entering unemployment in ``k + 1``, surviving ``(1 − 1/D)^(t−k−1)``, counted only if
        eligible at ``k`` and ``t − k − 1`` is below the cohort's maximum benefit months; paid at the level of
        month ``k``. Cohorts do not cross an inactive gap of the group (its job ended)."""
        r = g.rules
        if r is None:
            return np.zeros(self.N)
        c = self._cohorts.setdefault(g.group_id, _Cohorts(self.T, self.N))
        if t == 0 or not g.active[t - 1]:
            c.run_start = t
        u = self.state[g.group_id].expected_u[t]
        insured = self._insured_months(t)
        c.mass[t] = (1.0 - u) * g.hazard[t]
        c.level[t] = level
        c.eligible[t] = insured >= r.min_contribution_months
        c.max_months[t] = (r.max_months_under_25 if g.age[t] < 25 else
                           r.max_months_standard if insured >= r.contribution_months_standard
                           else r.max_months_short)
        k = np.arange(c.run_start, t)
        if k.size == 0:
            return np.zeros(self.N)
        j = t - 1 - k
        stay = 1.0 - 1.0 / max(g.mean_duration, 1.0)
        weight = c.mass[k] * stay ** j * c.eligible[k] * (j < c.max_months[k])
        return weight @ c.level[k]


class _Cohorts:
    """Loss cohorts of one group in the expected-value run (month of loss -> mass, benefit level, rules)."""

    def __init__(self, T: int, N: int) -> None:
        self.mass = np.zeros(T)
        self.level = np.zeros((T, N))
        self.eligible = np.zeros(T, dtype=bool)
        self.max_months = np.zeros(T)
        self.run_start = 0
