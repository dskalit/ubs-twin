"""``simulate_branch``: one branch, all paths at once (plan 03 §8)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

import numpy as np

from fintwin.engine.config import load_engine_config
from fintwin.engine.home import home_cash_message
from fintwin.engine.items import ResolvedEvent
from fintwin.engine.params import draw_params
from fintwin.engine.request import ScenarioRequest
from fintwin.engine.step import Simulator
from fintwin.engine.streams import StreamFactory, normalise_freeze
from fintwin.engine.timeline import Timeline
from fintwin.profile.models import Profile

MODES = ("normal", "ledger")


@dataclass
class ItemMeta:
    item_id: str
    label: str
    class_: str
    direction: str


@dataclass
class BranchRun:
    """Result of one branch simulation (plan 03 §8). All arrays are ``(n_paths, T)`` unless noted.

    ``cash``, ``investments``, ``debt``, ``home_value`` are closing balances of each month; ``price_index`` is
    ``P_t`` (1 at the first month). ``inflow``, ``outflow``, ``saving`` and ``interest`` are the flows of
    the monthly step, so that ``cash_t − cash_{t−1} = inflow − outflow + unfunded − saving + interest``
    (``outflow`` before the unfunded part is removed; plan 03 §7.7)
    (``cash_{−1}`` = the profile's cash). ``item_means`` is ``(n_items, T)``: the mean over paths of each item's
    monthly amount (positive; direction in ``item_meta``). ``tallies`` are per-path ``(N,)`` arrays.
    """

    branch_id: str
    label_path: tuple[str, ...]
    status: str
    messages: list[str]
    events: list[ResolvedEvent]
    timeline: Timeline
    n_paths: int
    months: list[str]
    freeze: frozenset[str]
    mode: str
    cash: np.ndarray
    investments: np.ndarray
    debt: np.ndarray
    home_value: np.ndarray
    price_index: np.ndarray
    inflow: np.ndarray
    outflow: np.ndarray
    saving: np.ndarray
    interest: np.ndarray
    unfunded: np.ndarray
    item_ids: list[str]
    item_meta: list[ItemMeta]
    item_means: np.ndarray
    tallies: dict[str, np.ndarray]
    capped_share: float
    warnings: list[tuple[str, str]] = field(default_factory=list)
    initial_cash: float = 0.0
    #: ``(item_id, kind)`` -> (T,) mean multiplier (kind: lifestyle | flex | credit_cut); only months != 1 matter
    multipliers: dict = field(default_factory=dict)
    lifestyle_ratio: list = field(default_factory=list)  # (from_t, mean income ratio, event_id)
    #: only with ``buy_home``: ``gross_income`` (T,) annual gross household income (mean over paths) and
    #: ``home_cash_start`` (N,) cash before the purchase month's flows
    extra: dict = field(default_factory=dict)

    @property
    def funding_gap(self) -> np.ndarray:
        """Cumulative unfunded spending (interest-free, included in ``debt`` and so in net worth)."""
        return np.cumsum(self.unfunded, axis=1)

    @property
    def liquid(self) -> np.ndarray:
        return self.cash + self.investments

    @property
    def net_worth(self) -> np.ndarray:
        return self.cash + self.investments + self.home_value - self.debt


def _meta(timeline: Timeline, item_ids: list[str]) -> list[ItemMeta]:
    meta = []
    for iid in item_ids:
        item = timeline.items.get(iid)
        if item is not None:
            meta.append(ItemMeta(iid, item.label, item.class_, item.direction))
        elif iid == "saving":
            meta.append(ItemMeta(iid, "Saving moved to investments", "balance_flow", "out"))
        elif iid == "unfunded":
            meta.append(ItemMeta(iid, "Funding gap (spending that could not be financed)", "balance_flow", "in"))
        elif iid == "interest":
            meta.append(ItemMeta(iid, "Interest on cash", "balance_flow", "in"))
        else:
            meta.append(ItemMeta(iid, "Overdraft interest", "balance_flow", "out"))
    return meta


def simulate_branch(profile: Profile, timeline: Timeline, request: ScenarioRequest,
                    freeze: Iterable[str] | None = None, *, n_paths: int | None = None, mode: str = "normal",
                    salary_z: Mapping[str, float] | None = None) -> BranchRun:
    """Simulate ``timeline`` for ``n_paths`` paths (default ``request.n_paths``) with seed ``request.seed``.

    ``freeze`` replaces the draws of source groups by central values (plan 03 §6): ``habits`` -> posterior
    means, ``salary`` -> z = 0 (``salary:job<k>`` freezes one job), ``macro`` -> long-run means, ``shocks`` ->
    monthly noise 0, events at their expectation, job loss by the expected-unemployment formula. With all four
    frozen every path equals the expected path (§9). ``salary_z`` sets z of job slots to given values
    (value of information). ``mode='ledger'`` is for the calibration backtest only (plan 03 §7.9): no inflation,
    wage growth, interest, returns, job loss, saving or flexibility cuts.
    """
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    freeze_set = normalise_freeze(freeze)
    n = n_paths if n_paths is not None else request.n_paths
    factory = StreamFactory(request.seed, n)
    cfg = load_engine_config()
    params = draw_params(profile, timeline, factory, freeze_set, salary_z or {}, float(cfg["size_cap_z"]))
    ledger = mode == "ledger"
    sim = Simulator(profile, timeline, factory, params, freeze_set, ledger)
    res = sim.run()
    messages = list(timeline.messages)
    if res.capped_share > 0:
        messages.append(f"{res.capped_share:.2%} of simulated event sizes were capped at the 99.9th percentile")
    warnings = list(timeline.warnings)
    share = float((res.tallies["months_at_credit_limit"] > 0).mean())
    if share > 0.05:
        warnings.append(("CREDIT_LIMIT_REACHED", f"{share:.0%} of simulated paths reach the credit limit of "
                         f"CHF {float(cfg['credit_limit_chf']):,.0f}; spending beyond it accumulates as an interest-free funding gap"))
    if timeline.home is not None:
        messages.append(home_cash_message(timeline.home, res.extra["home_cash_start"], warnings))
    gap = np.cumsum(res.unfunded, axis=1)  # interest-free funding gap, never repaid automatically
    debt = gap + np.broadcast_to(timeline.debt_balance if not ledger else
                           np.full(timeline.T, sum(d.principal_chf for d in profile.state.debts)),
                           (n, timeline.T)).copy()
    return BranchRun(
        branch_id=timeline.branch_id, label_path=timeline.label_path, status=timeline.status, messages=messages,
        events=list(timeline.events), timeline=timeline, n_paths=n, months=timeline.months, freeze=freeze_set,
        mode=mode, cash=res.cash, investments=res.investments, debt=debt, home_value=res.home,
        price_index=res.price_index, inflow=res.inflow, outflow=res.outflow, saving=res.saving,
        interest=res.interest, unfunded=res.unfunded, item_ids=res.item_ids, item_meta=_meta(timeline, res.item_ids),
        item_means=res.item_means, tallies=res.tallies, capped_share=res.capped_share,
        warnings=sorted(warnings), initial_cash=profile.state.cash_chf,
        multipliers=res.extra.get("multipliers", {}), lifestyle_ratio=res.extra.get("lifestyle_ratio", []),
        extra={k: v for k, v in res.extra.items() if k not in ("multipliers", "lifestyle_ratio")},
    )
