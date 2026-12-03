"""Compilation of a branch into a deterministic timeline (plan 03 §5).

``compile_branch(profile, branch, request)`` walks the branch's events in order; each template returns
modifiers (add / remove / scale / replace / set_context) which are applied immediately, so a later template
sees the context left by earlier ones. At the end the context-dependent items (rent, health insurance,
transport), the salary net-pay functions, the job groups (employment exposure), the lifestyle changes and the
macro parameters are derived. No random numbers are used here; all reference lookups happen per segment and
their warnings are collected into ``Timeline.warnings`` (plan 03 §7.10).
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from fintwin.engine.config import carryover_factor, load_engine_config
from fintwin.engine.context import CONTEXT_REFS, Context, ContextChange, age_group  # noqa: F401
from fintwin.engine.employment import build_groups
from fintwin.engine.items import (Assumption, HomeSpec, InvestSpec, Item, LifestyleChange, MacroSpec, PlannedSpec,
                                   ResolvedEvent)
from fintwin.engine.months import month_index, month_list, months_between
from fintwin.engine.netpay import NetPay, build_netpay, bvg_band, household_kind
from fintwin.engine.refs import Refs, canton_region, city_info
from fintwin.engine.request import Branch, ScenarioRequest
from fintwin.engine.trace import (FORMULAS, TraceInput, clip_note, TraceLayer, TraceSegment, config_input, profile_input,
                                  ref_input, user_input)
from fintwin.events.base import EventSpec, Modifier
from fintwin.profile.models import Category, Profile

INCOME_MAIN = "income_main"


@dataclass
class Timeline:
    """Everything the simulation needs about one branch, identical for all paths."""

    branch_id: str
    label_path: tuple[str, ...]
    T: int
    start_month: str
    months: list[str]
    contexts: list[Context]
    items: dict[str, Item]
    groups: list
    lifestyle: list[LifestyleChange]
    elasticities: dict[str, float]
    planned: list[PlannedSpec]
    macro: MacroSpec
    events: list[ResolvedEvent]
    modifiers: list[Modifier]
    warnings: list[tuple[str, str]]
    assumptions: list[Assumption]
    messages: list[str]
    job_slots: list[str]
    initial_insured: bool
    debt_balance: np.ndarray = None  # type: ignore[assignment]  # (T,) closing principal of the profile's debts + mortgage
    status: str = "ok"
    invest: InvestSpec = None  # type: ignore[assignment]  # saving and returns per month (plan 03 §7.7)
    home: HomeSpec | None = None  # the home bought in this branch (buy_home), if any

    def trace_segments(self) -> list[TraceSegment]:
        """All trace segments of all items, ordered by item then month."""
        return [seg for item in self.items.values() for seg in item.trace_segments()]


class TimelineBuilder:
    """State of a compilation; passed to the event templates as their ``CompileContext``."""

    def __init__(self, profile: Profile, request: ScenarioRequest, branch: Branch) -> None:
        self.profile = profile
        self.request = request
        self.branch = branch
        self.cfg = load_engine_config()
        self.refs = Refs()
        self.T = request.horizon_months
        self.start_month = request.start_month
        self.months = month_list(self.start_month, self.T)
        self.shift = months_between(profile.as_of_month, self.start_month)
        self.items: dict[str, Item] = {}
        self.modifiers: list[Modifier] = []
        self.events: list[ResolvedEvent] = []
        self.assumptions: list[Assumption] = []
        self.messages: list[str] = []
        self.lifestyle: list[LifestyleChange] = []
        self.branch_events: tuple[EventSpec, ...] = branch.events
        self._changes: list[ContextChange] = []
        self._seq = 0
        self._job_count = 0
        self.job_slots: list[str] = []
        self._initial = self._initial_context()
        self._region_factor: dict[str, tuple[float, tuple[TraceInput, ...]] | None] = {}
        self.planned_specs: list[PlannedSpec] = []
        self.elasticities: dict[str, float] = {}
        #: item id -> (from_t, to_t) months in which the item is paused by a career break (plan 03 §4.6)
        self.paused: dict[str, tuple[int, int]] = {}
        #: (from_t, amount, risk tolerance, event id) of ``invest_monthly`` events, in order of application
        self.invest_changes: list[tuple[int, float, str, str]] = []
        #: (T,) workload multiplier of the profile's current job (``change_workload``)
        self.workload_factor = np.ones(self.T)
        self.home: HomeSpec | None = None

    # -- time and context ---------------------------------------------------------------------------
    def age_at(self, t: int) -> int:
        """Age in whole years at month ``t`` (birthday unknown: one year per 12 months from as_of)."""
        return self.profile.context.age + (self.shift - 1 + t) // 12

    def t_of_month(self, month: str) -> int:
        return months_between(self.start_month, month)

    def _initial_context(self) -> Context:
        c = self.profile.context
        info = city_info(c.city_id)
        return Context(
            city_id=c.city_id, canton=c.canton, great_region=info.great_region if info else canton_region(c.canton),
            country=c.country, adults=c.household.adults, children=c.household.children,
            housing_rooms=c.housing_rooms, age=c.age,
            employment_mode=self.cfg["mode_of_status"].get(c.employment.status, "not_working"),
            education_completed=c.education.highest_completed, education_in_progress=c.education.in_progress,
            field_id=c.education.field_id, workload_pct=float(c.employment.workload_pct),
        )

    def base_context(self, t: int) -> Context:
        """The context at month ``t`` if no event happened (only the age moves)."""
        return self._initial.evolve({"age": self.age_at(t)})

    def context_at(self, t: int) -> Context:
        """Context at month ``t`` given all context changes applied so far."""
        ctx = self._initial
        for ch in sorted(self._changes, key=lambda c: (c.from_t, c.seq)):
            if ch.from_t > t:
                break
            if all(getattr(ctx, k) == v for k, v in ch.only_if):
                ctx = ctx.evolve(dict(ch.changes))
        return ctx.evolve({"age": self.age_at(t)})

    # -- items and modifiers ------------------------------------------------------------------------
    def new_item(self, item_id: str, label: str, class_: str, direction: str, kind: str, **kw) -> Item:
        return Item(item_id=item_id, label=label, class_=class_, direction=direction, kind=kind, T=self.T, **kw)

    def window(self, from_t: int, to_t: int | None) -> tuple[int, int]:
        lo = max(0, from_t)
        hi = self.T if to_t is None else min(self.T, to_t)
        return lo, max(lo, hi)

    def is_paused(self, item_id: str, t: int) -> bool:
        window = self.paused.get(item_id)
        return window is not None and window[0] <= t < window[1]

    def active_items(self, t: int, *, class_: str | None = None, kind: str | None = None,
                     prefix: str | None = None, include_paused: bool = False) -> list[Item]:
        """Items active in month ``t``; with ``include_paused`` also those paused by a career break at ``t``
        (an event that ends or replaces a job must also end the paused job, or it would resume)."""
        out = []
        for item in self.items.values():
            if not item.active[t] and not (include_paused and self.is_paused(item.item_id, t)):
                continue
            if (class_ and item.class_ != class_) or (kind and item.kind != kind) or (
                    prefix and not item.item_id.startswith(prefix)):
                continue
            out.append(item)
        return out

    def apply_all(self, mods: list[Modifier]) -> None:
        for mod in mods:
            self.apply(mod)

    def apply(self, mod: Modifier) -> None:
        """Apply one modifier (plan 03 §5.2)."""
        self.modifiers.append(mod)
        lo, hi = self.window(mod.from_t, mod.to_t)
        if mod.op in ("add", "replace"):
            if mod.op == "replace" and mod.item_id in self.items:
                self.items[mod.item_id].active[lo:] = False
            item: Item = mod.payload["item"]
            if item.item_id in self.items and mod.op == "add":
                raise ValueError(f"item '{item.item_id}' already exists")
            item.active[lo:hi] = True
            self.items[item.item_id] = item
        elif mod.op == "remove":
            if mod.item_id in self.items:
                self.items[mod.item_id].active[lo:hi] = False
        elif mod.op == "scale":
            item = self.items.get(mod.item_id)
            if item is not None:
                item.mult[lo:hi] *= mod.payload["factor"]
                if mod.payload.get("layer") is not None:
                    item.layers.append(mod.payload["layer"])
        elif mod.op == "set_context":
            self._seq += 1
            self._changes.append(ContextChange(
                mod.from_t, self._seq, tuple(sorted(mod.payload["changes"].items())),
                tuple(sorted(mod.payload.get("only_if", {}).items()))))
        else:
            raise ValueError(f"unknown modifier op {mod.op!r}")

    def next_job_slot(self) -> str:
        """``job<k>``: the k-th ``start_job`` along the branch (plan 03 §6)."""
        self._job_count += 1
        slot = f"job{self._job_count}"
        self.job_slots.append(slot)
        return slot

    def resolve_event(self, event: EventSpec, end_t: int | None = None) -> None:
        self.events.append(ResolvedEvent(event.id, event.template, event.label, event.start_t, end_t))

    def warn(self, code: str, message: str) -> None:
        self.refs.warn(code, message)

    def assume(self, a: Assumption) -> None:
        if a not in self.assumptions:
            self.assumptions.append(a)

    # -- regional wage level (plan 03 §4.2) ---------------------------------------------------------
    def regional_wage_factor(self, region: str | None) -> tuple[float, tuple[TraceInput, ...]]:
        """Median over all occupations of (median salary in ``region`` ÷ Swiss median); (1.0, ()) if
        unavailable. Computed once per compile."""
        from fintwin.reference import catalog
        from fintwin.reference.catalog import GeoKey

        if region is None:
            return 1.0, ()
        if region in self._region_factor:
            cached = self._region_factor[region]
            return cached if cached is not None else (1.0, ())
        ratios: list[float] = []
        first_ref = None
        for occ in catalog.catalogue_ids("occupations"):
            keys = {"occupation_id": occ, "age_band": "all"}
            reg = self.refs.lookup("salaries_occupations", "gross_monthly_salary_fte", "median", keys,
                                   geo=GeoKey("region", region), drop=("age_band",))
            swiss = self.refs.lookup("salaries_occupations", "gross_monthly_salary_fte", "median", keys,
                                     geo=GeoKey("country", "CH"), drop=("age_band",))
            if reg is None or swiss is None or reg.fallback_level != "region" or swiss.value <= 0:
                continue
            first_ref = first_ref or reg
            ratios.append(reg.value / swiss.value)
        if not ratios:
            self.warn("REFERENCE_MISSING", f"no regional salary level for region {region}; factor 1.0 used")
            self._region_factor[region] = None
            return 1.0, ()
        factor = float(np.median(ratios))
        regional = ref_input(f"wage level in region {region} vs. Switzerland (median over {len(ratios)} "
                             "occupations)", first_ref, value=factor, unit="ratio", fallback_level="region")
        regional = replace(regional, source_note=clip_note(
            f"median over {len(ratios)} occupations of (regional median / Swiss median); first row: {first_ref.note}"
            if first_ref is not None and first_ref.note else None))
        inputs = (regional,)
        self._region_factor[region] = (factor, inputs)
        return factor, inputs

    # -- profile items ------------------------------------------------------------------------------
    def init_profile_items(self) -> None:
        """Items of the profile as of ``as_of_month`` and the baseline modifiers (plan 03 §7.8)."""
        for cat in self.profile.categories:
            self.items[cat.category] = self._profile_item(cat)
        prefs = self.profile.preferences
        if prefs.income_ends_month and INCOME_MAIN in self.items:
            t_end = max(0, self.t_of_month(prefs.income_ends_month))
            self.apply(Modifier("remove", INCOME_MAIN, t_end, None))
        for i, pc in enumerate(prefs.planned_changes):
            self._planned(i, pc)

    def _profile_item(self, cat: Category) -> Item:
        is_income = cat.class_ == "income"
        is_context = cat.class_ == "context_cost" and cat.category in CONTEXT_REFS
        kind = "profile_event" if cat.model == "event" else ("context_stream" if is_context else "profile_stream")
        item = self.new_item(
            cat.category, cat.label, cat.class_, cat.direction, kind, category=cat.category,
            index="wage" if is_income else "price", flexible=cat.flexible, habit=cat.class_ == "habit_cost",
            group="current" if is_income and (cat.category == INCOME_MAIN or cat.model == "event") else None,
            requires=INCOME_MAIN if is_income and cat.model == "event" else None,
        )
        item.active[:] = True
        item.layers.append(self._profile_layer(cat, kind))
        if kind == "context_stream":
            pf = cat.personal_factor
            item.ref_asof = pf.reference.value_chf if pf else None
            item.ref_default_factor = pf is None
        return item

    def _profile_layer(self, cat: Category, kind: str) -> TraceLayer:
        sign = "in" if cat.direction == "in" else "out"
        if cat.model == "event" and cat.event is not None:
            ev = cat.event
            inputs = (profile_input("chance per eligible month", ev.probability, "fraction"),
                      profile_input("typical size (median)", ev.size_median_chf, "CHF"),
                      profile_input("eligible calendar months", ",".join(str(m) for m in ev.eligible_months),
                                    "month"))
            formula = FORMULAS[f"profile_event_{sign}"]
        else:
            st = cat.stream
            inputs = (profile_input("your typical monthly amount (posterior mean)",
                                    st.mean_chf if st else 0.0, "CHF/month"),
                      profile_input("month-to-month noise (sd)", st.noise_sd_chf if st else 0.0, "CHF/month"),
                      profile_input("months of your history", cat.months_observed, "months"))
            formula = FORMULAS["context_before" if kind == "context_stream" else f"profile_stream_{sign}"]
        return TraceLayer("base", 0, self.T, formula, inputs)

    def _planned(self, index: int, pc) -> None:
        item = self.items.get(pc.category)
        if item is None:
            self.warn("PLANNED_CHANGE_IGNORED", f"planned change for unknown category '{pc.category}'")
            return
        t0 = max(0, self.t_of_month(pc.from_month))
        sd = float(self.cfg["planned_change_sd"][pc.confidence])
        self.planned_specs.append(PlannedSpec(pc.category, t0, pc.change_pct, sd, index, pc.confidence))
        item.layers.append(TraceLayer("extra", t0, self.T, FORMULAS["planned"], (
            user_input(f"your planned change of {item.label.lower()} (answer, confidence {pc.confidence})",
                       pc.change_pct, "%"),)))

    # -- finishing ----------------------------------------------------------------------------------
    def finish(self) -> Timeline:
        contexts = [self.context_at(t) for t in range(self.T)]
        for item in self.items.values():
            if item.requires:
                parent = self.items.get(item.requires)
                item.active &= parent.active if parent is not None else False
        self._build_context_items(contexts)
        self._build_salary_netpays(contexts)
        debt_balance = self._build_debts()
        if self.home is not None:
            debt_balance = debt_balance + self.home.mortgage
        groups, initial_insured = build_groups(self, contexts)
        self._build_lifestyle()
        macro = self._macro()
        invest, macro = self._build_invest(macro)
        return Timeline(
            branch_id=self.branch.branch_id, label_path=self.branch.label_path, T=self.T,
            start_month=self.start_month, months=self.months, contexts=contexts, items=self.items,
            groups=groups, lifestyle=self.lifestyle, elasticities=self.elasticities, planned=self.planned_specs,
            macro=macro, events=sorted(self.events, key=lambda e: (e.start_t, e.event_id)),
            modifiers=self.modifiers,
            warnings=sorted(set(self.refs.warnings) | set(self.branch.warnings)),
            assumptions=self.assumptions, messages=self.messages, job_slots=self.job_slots,
            initial_insured=initial_insured, debt_balance=debt_balance, invest=invest, home=self.home,
        )

    # profile debts: deterministic repayment schedule (plan 03 §7.7)
    def _build_debts(self) -> np.ndarray:
        balance = np.zeros(self.T)
        for debt in self.profile.state.debts:
            r_m = (1.0 + debt.annual_interest_rate) ** (1.0 / 12.0) - 1.0
            principal, pay = debt.principal_chf, np.zeros(self.T)
            for t in range(self.T):
                due = principal * (1.0 + r_m)
                pay[t] = min(debt.monthly_payment_chf, due)
                principal = due - pay[t]
                balance[t] += principal
            item = self.new_item(f"debt_payment:{debt.debt_id}", f"Debt payment ({debt.type.replace('_', ' ')})",
                                 "balance_flow", "out", "debt")
            item.amounts = pay
            item.active[:] = pay > 0
            item.layers.append(TraceLayer("base", 0, self.T, FORMULAS["debt_payment"], (
                profile_input("monthly payment", debt.monthly_payment_chf, "CHF/month"),
                profile_input("interest rate", debt.annual_interest_rate, "fraction/year"))))
            self.items[item.item_id] = item
        return balance

    # context-dependent costs (plan 03 §7.3)
    def _build_context_items(self, contexts: list[Context]) -> None:
        for cat in self.profile.categories:
            ref = CONTEXT_REFS.get(cat.category) if cat.class_ == "context_cost" else None
            item = self.items.get(cat.category)
            if ref is None or item is None:
                continue
            keys = [ref.key(c) for c in contexts]
            asof_key = ref.key(self.base_context(0))
            series = np.full(self.T, np.nan)
            own_run, t = True, 0
            while t < self.T:
                end = t + 1
                while end < self.T and keys[end] == keys[t]:
                    end += 1
                if own_run and keys[t] == asof_key:
                    t = end
                    continue
                own_run = False
                res = ref.resolve(contexts[t], self.refs, self.start_month)
                if res is None:
                    self.warn("REFERENCE_MISSING", f"{cat.category}: no reference value after the context "
                                                   f"change in month {self.months[t]}; your own amount is kept")
                else:
                    series[t:end] = res.value
                    item.layers.append(self._context_layer(cat, res, t, end))
                t = end
            item.ref_series = series

    def _context_layer(self, cat: Category, res, from_t: int, to_t: int) -> TraceLayer:
        pf = cat.personal_factor
        label = res.reference_label or "reference value"
        carry = self.cfg["context_factor_carryover"].get(cat.category)
        if pf is not None and carry is not None:
            name = cat.category.replace("_", " ")
            dampened = float(carryover_factor(pf.value, cat.category, tuple(self.cfg["factor_clip"])))
            lo, hi = carry["clip"]
            formula = (f"{label} for the new context × your {name} level, partly carried over "
                       f"(your factor ^ exponent, limited){res.formula_suffix} × price index")
            inputs = (*res.inputs,
                      profile_input(f"your {name} level, partly carried over "
                                    "(your own level ÷ reference level, dampened)", dampened, "ratio"),
                      config_input(f"carry-over exponent of your {name} level", float(carry["exponent"]), "ratio",
                                   "placeholder"),
                      config_input(f"limits of your {name} level after the change", f"{lo:g} to {hi:g}", "ratio",
                                   "placeholder"))
        elif pf is not None:
            formula = f"{label} for the new context × your personal factor{res.formula_suffix} × price index"
            inputs = (*res.inputs, profile_input("your personal factor (own level ÷ reference level)",
                                                  pf.value, "ratio"))
        else:
            formula = (f"{label} for the new context × 1.0 (no personal factor available)"
                       f"{res.formula_suffix} × price index")
            inputs = res.inputs
            self.warn("FACTOR_DEFAULTED", f"{cat.category}: no personal factor was available at as_of; "
                                          "factor 1.0 used after the context change")
        return TraceLayer("base", from_t, to_t, formula, inputs)

    # salary net pay (plan 03 §7.2)
    def _build_salary_netpays(self, contexts: list[Context]) -> None:
        shared: dict[tuple, NetPay] = {}
        for item in self.items.values():
            if item.salary is None:
                continue
            netpays: list[NetPay] = []
            local: dict[tuple, int] = {}
            idx = np.zeros(self.T, dtype=int)
            for t in range(self.T):
                if not item.active[t]:
                    continue
                ctx = contexts[t]
                key = (ctx.canton, household_kind(ctx.adults, ctx.children), bvg_band(ctx.age),
                       month_index(self.months[t]) // 12)
                if key not in shared:
                    shared[key] = build_netpay(self.refs, key[0], key[1], ctx.age, self.months[t],
                                               self.start_month)
                if key not in local:
                    local[key] = len(netpays)
                    netpays.append(shared[key])
                idx[t] = local[key]
            item.salary.netpays, item.salary.netpay_idx = netpays, idx
            self._netpay_layers(item, netpays, idx)

    def _netpay_layers(self, item: Item, netpays: list[NetPay], idx: np.ndarray) -> None:
        t = 0
        while t < self.T:
            end = t + 1
            while end < self.T and idx[end] == idx[t] and item.active[end] == item.active[t]:
                end += 1
            if item.active[t] and netpays:
                item.layers.append(TraceLayer("extra", t, end, "", netpays[idx[t]].inputs))
            t = end

    # lifestyle (plan 03 §7.4)
    def _build_lifestyle(self) -> None:
        self.elasticities = {}
        if not self.lifestyle:
            return
        pref = self.profile.preferences.lifestyle_multiplier
        table_ok = True
        for item in self.items.values():
            if not item.habit or item.category is None:
                continue
            ref = None
            if table_ok:
                ref = self._elasticity_ref(item.category)
                table_ok = ref is not None or table_ok
            if ref is not None:
                eps, inp = ref.value, ref_input(f"income elasticity of {item.label.lower()}", ref, unit="ratio")
            else:
                eps = float(self.cfg["default_income_elasticity"])
                inp = config_input(f"income elasticity of {item.label.lower()} (default, not sourced)", eps,
                                   "ratio", "placeholder")
            self.elasticities[item.category] = eps
            first = min(lc.from_t for lc in self.lifestyle)
            item.layers.append(TraceLayer("extra", first, self.T, FORMULAS["lifestyle"], (
                inp, profile_input("your lifestyle preference", pref, "multiplier"))))

    _elasticity_missing = False

    def _elasticity_ref(self, category: str):
        if self._elasticity_missing:
            return None
        from fintwin.reference.catalog import ReferenceMissing
        from fintwin.reference.lookup import lookup

        try:
            return self.refs.note(lookup("spending_elasticities", "income_elasticity", ("value", "mean"),
                                         {"model_category": category}))
        except ReferenceMissing as exc:
            if not self._elasticity_missing:
                self._elasticity_missing = True
                self.warn("REFERENCE_MISSING", f"{exc}; default income elasticity "
                                               f"{self.cfg['default_income_elasticity']} used (placeholder)")
            return None

    # saving and investment returns per month (plan 03 §7.7; ``invest_monthly`` replaces them from its start)
    def _build_invest(self, macro: MacroSpec) -> tuple[InvestSpec, MacroSpec]:
        prefs = self.profile.preferences
        spec = InvestSpec(np.full(self.T, float(prefs.monthly_saving_chf)), np.full(self.T, macro.return_mean),
                          np.full(self.T, macro.return_sd))
        if not self.invest_changes:
            return spec, macro
        extra: list[TraceInput] = []
        pref_inputs = (user_input("monthly saving", prefs.monthly_saving_chf, "CHF/month"),
                       user_input("emergency buffer", prefs.emergency_buffer_chf, "CHF"))
        segments: list[tuple[int, int, tuple[TraceInput, ...]]] = []
        starts = [c[0] for c in self.invest_changes] + [self.T]
        if starts[0] > 0:
            segments.append((0, starts[0], pref_inputs))
        for k, (t0, amount, risk, _event_id) in enumerate(self.invest_changes):
            mean = self.refs.lookup("macro", "annual_rate", "mean", {"series": f"portfolio_return_{risk}"},
                                    period="long_run")
            sd = self.refs.lookup("macro", "annual_rate", "sd", {"series": f"portfolio_return_{risk}"},
                                  period="long_run")
            if mean is None or sd is None:
                self.warn("REFERENCE_MISSING", f"portfolio return for risk '{risk}' missing; the profile's "
                                               "portfolio return is kept")
                m_t, s_t = macro.return_mean, macro.return_sd
            else:
                m_t, s_t = mean.value, sd.value
                extra += [ref_input(f"portfolio return, {risk} risk (mean)", mean),
                          ref_input(f"portfolio return, {risk} risk (sd)", sd)]
            spec.saving[t0:] = amount
            spec.return_mean[t0:] = m_t
            spec.return_sd[t0:] = s_t
            inputs: tuple[TraceInput, ...] = (user_input("monthly amount to invest", amount, "CHF/month"),
                                              user_input("investment style", risk, ""),
                                              user_input("emergency buffer", prefs.emergency_buffer_chf, "CHF"))
            segments.append((t0, min(starts[k + 1], self.T), inputs))
        spec.segments = [seg for seg in segments if seg[1] > seg[0]]
        merged = tuple(dict.fromkeys(macro.inputs + tuple(extra)))
        return spec, replace(macro, inputs=merged)

    # macro and balance parameters (plan 03 §7.1, §7.7)
    def _macro(self) -> MacroSpec:
        refs = self.refs
        inputs: list[TraceInput] = []

        def long_run(series: str, stat: str, label: str, default: float = 0.0) -> float:
            ref = refs.lookup("macro", "annual_rate", stat, {"series": series}, period="long_run")
            if ref is None:
                return default
            inputs.append(ref_input(label, ref))
            return ref.value

        risk = self.profile.preferences.risk_tolerance
        od = refs.rule("overdraft_interest_annual", self.profile.context.canton)
        if od is not None:
            inputs.append(ref_input("overdraft interest rate", od))
        return MacroSpec(
            inflation_mean=long_run("cpi_inflation", "mean", "long-run inflation (mean)"),
            inflation_sd=long_run("cpi_inflation", "sd", "long-run inflation (sd)"),
            wage_mean=long_run("nominal_wage_growth", "mean", "long-run wage growth (mean)"),
            wage_sd=long_run("nominal_wage_growth", "sd", "long-run wage growth (sd)"),
            return_mean=long_run(f"portfolio_return_{risk}", "mean", f"portfolio return, {risk} risk (mean)"),
            return_sd=long_run(f"portfolio_return_{risk}", "sd", f"portfolio return, {risk} risk (sd)"),
            savings_rate=long_run("savings_deposit_rate", "mean", "savings deposit rate"),
            overdraft_rate=od.value if od is not None else 0.0, risk_tolerance=risk, inputs=tuple(inputs),
        )


def compile_branch(profile: Profile, branch: Branch, request: ScenarioRequest) -> Timeline:
    """Compile ``branch`` (baseline: no events) into a :class:`Timeline` (plan 03 §5)."""
    from fintwin.events.registry import get_template

    builder = TimelineBuilder(profile, request, branch)
    builder.init_profile_items()
    for event in branch.events:
        builder.apply_all(get_template(event.template).compile(event, builder))
    return builder.finish()
