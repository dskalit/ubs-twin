"""Checks of a home purchase (``buy_home``, plan 03 §4.6).

Two kinds of checks, both stated in plain words in the branch's ``messages``:

* **Expected path** (:func:`home_verdict`): equity (own funds ≥ minimum share of the price, of which a hard-equity
  share is cash), affordability (cost at the imputed interest rate + maintenance + amortisation ≤ maximum share of
  the expected gross income) and cash on hand for the down payment. A failed check makes the branch
  ``infeasible``; it is still simulated and flagged.
* **All paths** (:func:`home_cash_message`): the share of simulated futures in which cash on hand at the start of
  the purchase month is below the down payment.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from fintwin.engine.items import HomeSpec

if TYPE_CHECKING:  # pragma: no cover
    from fintwin.engine.simulate import BranchRun

#: warn when more than this share of paths cannot pay the down payment from cash
CASH_SHORT_WARN_SHARE = 0.05


def chf(x: float) -> str:
    return f"CHF {x:,.0f}"


def home_cash_message(spec: HomeSpec, cash_start: np.ndarray, warnings: list[tuple[str, str]]) -> str:
    """Share of paths whose cash at the start of the purchase month is below the down payment (message; a
    ``DOWN_PAYMENT_CASH_SHORT`` warning is added to ``warnings`` above 5 %)."""
    share = float((cash_start < spec.down_payment).mean())
    text = (f"Down payment of {chf(spec.down_payment)} in {spec.month}: cash on hand at the start of that month is "
            f"too low in {share:.0%} of the simulated futures; the missing amount is then financed by the overdraft "
            "and the funding gap, not by a larger mortgage.")
    if share > CASH_SHORT_WARN_SHARE:
        warnings.append(("DOWN_PAYMENT_CASH_SHORT", f"{share:.0%} of simulated paths do not have "
                                                    f"{chf(spec.down_payment)} in cash in {spec.month}"))
    return text


@dataclass(frozen=True)
class HomeVerdict:
    feasible: bool
    messages: list[str]


def annual_cost(spec: HomeSpec) -> tuple[float, float, float]:
    """``(interest at the imputed rate, maintenance, amortisation)`` per year in CHF (FINMA affordability)."""
    r = spec.rules
    mortgage = spec.price - spec.down_payment
    excess = max(0.0, mortgage - r["mortgage_amortise_to_share"] * spec.price)
    return (r["mortgage_imputed_rate"] * mortgage, r["home_maintenance_rate"] * spec.price,
            excess / r["mortgage_amortise_years"])


def home_verdict(spec: HomeSpec, expected: BranchRun) -> HomeVerdict:
    """Equity, affordability and cash checks on the expected path (all groups frozen, one path)."""
    r = spec.rules
    msgs: list[str] = []
    ok = True
    equity = spec.down_payment / spec.price
    if equity < r["mortgage_min_equity_share"]:
        ok = False
        msgs.append(f"Equity check failed: own funds of {chf(spec.down_payment)} are {equity:.0%} of the price, "
                    f"banks usually ask for at least {r['mortgage_min_equity_share']:.0%} "
                    f"({chf(r['mortgage_min_equity_share'] * spec.price)}).")
    if equity < r["mortgage_min_hard_equity_share"]:
        ok = False
        msgs.append(f"Equity check failed: at least {r['mortgage_min_hard_equity_share']:.0%} of the price "
                    f"({chf(r['mortgage_min_hard_equity_share'] * spec.price)}) must be own cash or savings, not "
                    "pension-fund money; you have "
                    f"{equity:.0%}.")
    if equity >= r["mortgage_min_equity_share"]:
        msgs.append(f"Equity check passed: own funds are {equity:.0%} of the price "
                    f"(minimum {r['mortgage_min_equity_share']:.0%}).")
    interest, maintenance, amortisation = annual_cost(spec)
    cost = interest + maintenance + amortisation
    income = float(expected.extra["gross_income"][spec.start_t])
    limit = r["mortgage_max_cost_to_income"]
    breakdown = (f"{chf(cost)} per year ({r['mortgage_imputed_rate']:.0%} interest on the mortgage = "
                 f"{chf(interest)}, maintenance {chf(maintenance)}, amortisation {chf(amortisation)})")
    if income <= 0:
        ok = False
        msgs.append(f"Affordability check failed: no income is expected in {spec.month}, the home would cost "
                    f"{breakdown}.")
    elif cost / income > limit:
        ok = False
        msgs.append(f"Affordability check failed: the home would cost {breakdown}, that is {cost / income:.0%} of "
                    f"the expected gross income of {chf(income)}; banks allow at most {limit:.0%}.")
    else:
        msgs.append(f"Affordability check passed: the home would cost {breakdown}, that is {cost / income:.0%} of "
                    f"the expected gross income of {chf(income)} (limit {limit:.0%}).")
    cash = float(expected.extra["home_cash_start"].mean())
    if cash < spec.down_payment:
        ok = False
        msgs.append(f"Cash check failed: the expected cash at the start of {spec.month} is {chf(cash)}, less than "
                    f"the down payment of {chf(spec.down_payment)}.")
    return HomeVerdict(ok, msgs)


def apply_home_checks(timeline, run: BranchRun, expected_run: BranchRun) -> None:
    """Add the verdict to ``run``: its messages, and ``status = 'infeasible'`` if a check failed."""
    if timeline.home is None:
        return
    verdict = home_verdict(timeline.home, expected_run)
    run.messages.extend(verdict.messages)
    if not verdict.feasible:
        run.status = "infeasible"
