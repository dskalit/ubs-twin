"""Items of the monthly budget and the structures around them (plan 03 §5.2).

An :class:`Item` is one line of the budget with an ``active`` mask over the months, deterministic
multipliers and trace layers. The per-path amount is computed by ``engine/step.py`` from the item's kind:

=================  ====================================================================================
kind               amount per path and month
=================  ====================================================================================
profile_stream     ``max(0, μ_p + σ_p·ε_t) × multipliers_t`` (μ_p, σ_p from the NIG posterior)
context_stream     like profile_stream where ``ref_series`` is NaN; else ``ref_t × factor_p × (1 + ε_t·σ_p/μ_p)``
profile_event      ``occurs_t × size_t × multipliers_t``
salary             net pay of the job (``engine/netpay.py``)
schedule / fixed   deterministic amounts (``amounts``), optionally indexed
benefit            unemployment benefit of a job group (``engine/employment.py``)
debt               monthly payment of a profile debt
=================  ====================================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from fintwin.engine.netpay import NetPay
from fintwin.engine.trace import TraceInput, TraceLayer, TraceSegment

KINDS = ("profile_stream", "context_stream", "profile_event", "salary", "schedule", "fixed", "benefit", "debt")


@dataclass
class SalarySpec:
    """Gross-salary distribution of one job over the months (plan 03 §4.2, §7.2).

    ``G_t = exp(mu_ln_t + sigma_ln_t · z_p) × workload_t × W_t / W_anchor`` (annual CHF), where ``mu_ln`` is
    already uprated to ``start_month``.
    """

    slot: str  # job1, job2, … (stream key)
    mu_ln: np.ndarray
    sigma_ln: np.ndarray
    workload: np.ndarray  # fraction of full time; known offers use 1.0 (the offer is the actual gross)
    netpays: list[NetPay]
    netpay_idx: np.ndarray  # (T,) index into netpays
    anchor_t: int = 0
    known: bool = False
    start_t: int = 0
    event_id: str = ""
    #: fixed-term contract (a doctoral position, plan 07 A): no job-loss process while it lasts
    fixed_term: bool = False


@dataclass
class BenefitRules:
    """Unemployment-insurance rules resolved once per branch (plan 03 §7.5)."""

    replacement_standard: float
    replacement_dependants: float
    low_income_threshold_monthly: float
    min_contribution_months: float
    framework_months: int
    contribution_months_standard: float
    max_months_standard: float
    max_months_short: float
    max_months_under_25: float
    alv_ceiling: float
    inputs: tuple[TraceInput, ...] = ()


@dataclass
class JobGroup:
    """Employment exposure of one source of employment income: the profile's ``current`` job or ``job<k>``."""

    group_id: str  # current | job1 | …
    active: np.ndarray  # (T,) bool: job-loss process on and income at stake
    hazard: np.ndarray  # (T,) monthly job-loss probability (0 where inactive)
    mean_duration: float  # months, geometric mean
    income_items: list[str]  # items replaced by benefits while unemployed
    netpays: list[NetPay]
    netpay_idx: np.ndarray
    age: np.ndarray  # (T,) int
    children: np.ndarray  # (T,) int
    rules: BenefitRules | None
    base_item: str | None = None  # current job: income item whose mean defines the gross (μ_p of income_main)
    salary_item: str | None = None  # new job: salary item
    initially_insured: bool = False
    inputs: tuple[TraceInput, ...] = ()
    start_t: int = 0
    #: current job after a move: net-pay functions of the *as_of* canton (same household, age band, year) and
    #: the months in which the person lives in another canton (plan 03 §4.3)
    base_netpays: list[NetPay] | None = None
    base_idx: np.ndarray | None = None
    relocated: np.ndarray | None = None
    #: fixed-term contract: hazard 0, no benefit item, no "share unemployed" trace layer (plan 07 A)
    fixed_term: bool = False
    #: current job after ``change_workload``: (T,) multiplier new ÷ old workload of the as_of gross salary
    #: (plan 03 §4.6); None = never changed
    workload_factor: np.ndarray | None = None


@dataclass(frozen=True)
class LifestyleChange:
    """From ``from_t`` habit costs follow ``clip(r)^(elasticity × lifestyle preference)`` where ``r`` is the
    expected net monthly income of the new job (plus kept current income) over the profile's income."""

    from_t: int
    salary_item: str
    keep_current: bool
    event_id: str


@dataclass(frozen=True)
class PlannedSpec:
    """A planned change of a category (plan 01 §7) as a per-path multiplier from ``from_t``."""

    category: str
    from_t: int
    change_pct: float
    sd: float
    index: int
    confidence: str


@dataclass
class InvestSpec:
    """Saving and investment-return parameters per month (plan 03 §7.7, §4.6 ``invest_monthly``): the profile's
    preference saving and portfolio, replaced from the start month of an ``invest_monthly`` event."""

    saving: np.ndarray  # (T,) CHF/month moved from cash to investments
    return_mean: np.ndarray  # (T,) annual
    return_sd: np.ndarray  # (T,) annual
    #: trace of the saving item: ``(from_t, to_t, inputs)``; empty = the profile's preference over the whole horizon
    segments: list = field(default_factory=list)


@dataclass
class HomeSpec:
    """A home bought by ``buy_home`` (plan 03 §4.6). All amounts nominal CHF; the mortgage schedule is
    deterministic (rate held constant, linear amortisation)."""

    event_id: str
    start_t: int
    month: str
    price: float
    down_payment: float
    product: str
    rate_annual: float
    property_type: str
    city_id: str
    rooms: str
    mortgage: np.ndarray  # (T,) closing mortgage balance
    amortisation_monthly: float
    amortise_months: int
    #: rules of the affordability and equity checks, by id (value)
    rules: dict[str, float]
    rule_inputs: tuple[TraceInput, ...] = ()


@dataclass(frozen=True)
class MacroSpec:
    """Long-run macro and balance parameters of one branch (plan 03 §7.1, §7.7); all annual fractions."""

    inflation_mean: float
    inflation_sd: float
    wage_mean: float
    wage_sd: float
    return_mean: float
    return_sd: float
    savings_rate: float
    overdraft_rate: float
    risk_tolerance: str
    inputs: tuple[TraceInput, ...] = ()


@dataclass
class Item:
    """One budget line. Amounts are positive; ``direction`` ('in' / 'out') carries the sign."""

    item_id: str
    label: str
    class_: str  # income | habit_cost | context_cost | decision_cost | shock | balance_flow
    direction: str
    kind: str
    T: int
    category: str | None = None  # profile category id (profile_stream/context_stream/profile_event)
    active: np.ndarray = field(default=None)  # type: ignore[assignment]
    mult: np.ndarray = field(default=None)  # type: ignore[assignment]
    ref_series: np.ndarray | None = None  # context_stream: reference CHF at start_month prices, NaN = own
    ref_default_factor: bool = False  # context_stream: use factor 1.0 instead of the personal factor
    ref_asof: float | None = None  # context_stream: reference value at as_of (personal factor denominator)
    amounts: np.ndarray | None = None  # schedule / fixed: CHF per month at start_month prices
    index: str | None = None  # 'price' | 'wage' | None
    group: str | None = None  # job group whose unemployment replaces this item
    flexible: bool = False
    habit: bool = False
    requires: str | None = None  # event income item active only while this item is active (bonus)
    index_base_t: int = 0  # index applies as P_t / P_base (home maintenance follows prices since the purchase)
    no_cut: bool = False  # never reduced by the credit-limit cut of flexible spending (down payment)
    salary: SalarySpec | None = None
    layers: list[TraceLayer] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.active is None:
            self.active = np.zeros(self.T, dtype=bool)
        if self.mult is None:
            self.mult = np.ones(self.T)

    def trace_segments(self, extra_layers: tuple[TraceLayer, ...] = ()) -> list[TraceSegment]:
        """Trace segments over the item's active months: per month the latest ``base`` layer plus all ``extra``
        layers covering it; runs of equal combinations become one segment. ``extra_layers`` are run-time layers
        (applied multipliers and cuts of the expected path) added after the compile-time ones."""
        layers = [*self.layers, *extra_layers]
        signature: list[tuple | None] = []
        for t in range(self.T):
            if not self.active[t]:
                signature.append(None)
                continue
            base = max((i for i, ly in enumerate(layers)
                        if ly.kind == "base" and ly.from_t <= t < ly.to_t), default=None)
            extras = tuple(i for i, ly in enumerate(layers)
                           if ly.kind == "extra" and ly.from_t <= t < ly.to_t)
            signature.append(None if base is None else (base, extras))
        segments: list[TraceSegment] = []
        t = 0
        while t < self.T:
            sig = signature[t]
            end = t + 1
            while end < self.T and signature[end] == sig:
                end += 1
            if sig is not None:
                base, extras = sig
                formula = layers[base].formula + "".join(layers[i].formula for i in extras)
                inputs = tuple(dict.fromkeys(layers[base].inputs
                                             + tuple(x for i in extras for x in layers[i].inputs)))
                segments.append(TraceSegment(self.item_id, self.label, self.class_, self.direction, t, end,
                                             formula, inputs))
            t = end
        return segments


@dataclass(frozen=True)
class Assumption:
    """An input the user should check (plan 04 §7.2); same fields as ``assumption`` in the result contract."""

    name: str
    value: float | str
    unit: str
    quality: str  # estimate | placeholder | config
    origin: str  # reference | rule | config
    source_id: str | None
    used_in: tuple[str, ...]
    source_note: str | None = None


@dataclass(frozen=True)
class ResolvedEvent:
    """An event with its resolved start and end month index (``end_t`` None = open ended)."""

    event_id: str
    template: str
    label: str
    start_t: int
    end_t: int | None
