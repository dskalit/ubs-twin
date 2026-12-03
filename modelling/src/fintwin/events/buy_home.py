"""``buy_home`` (plan 03 §4.6): a home bought with a mortgage.

At the start month: the rent stops, the person moves to the home's city, the own funds move from cash into home
equity, and three items start: ``mortgage_interest`` (rate of the chosen product from ``mortgage_rates.csv``,
held constant), ``mortgage_amortisation`` (linear to the target share of the price within the period) and
``home_maintenance`` (rule ``home_maintenance_rate`` on the home value). Balances: ``home_value`` (follows the price
index, in net worth) and ``mortgage`` (in debt). Equity and affordability are checked on the expected path after
the simulation (``engine/home.py``); a failed check makes the branch ``infeasible``, it is still simulated.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from fintwin.engine.errors import RequestError, ScenarioError
from fintwin.engine.items import Assumption, HomeSpec
from fintwin.engine.refs import city_info, geo_for
from fintwin.engine.trace import FORMULAS, TraceLayer, ref_input, user_input
from fintwin.events.base import EventSpec, Modifier, ValidationContext
from fintwin.events.move import move_modifiers

RULES = ("mortgage_imputed_rate", "mortgage_max_cost_to_income", "mortgage_min_equity_share",
         "mortgage_min_hard_equity_share", "mortgage_amortise_to_share", "mortgage_amortise_years",
         "home_maintenance_rate")
PRODUCT_LABELS = {"saron": "SARON", "fixed_5y": "fixed 5 years", "fixed_10y": "fixed 10 years"}


class BuyHomeTemplate:
    id = "buy_home"

    def validate(self, params: dict, ctx: ValidationContext) -> dict:
        if params["down_payment_chf"] > params["price_chf"]:
            raise RequestError(f"{ctx.where}: parameter 'down_payment_chf' cannot be more than the price "
                               f"({params['price_chf']:,.0f})", "INVALID_PARAMS")
        return params

    def compile(self, event: EventSpec, ctx: Any) -> list[Modifier]:
        p, s = event.params, event.start_t
        if ctx.home is not None:
            raise ScenarioError(f"event '{event.id}': a branch can contain only one home purchase")
        info = city_info(p["city_id"])
        if info is None:
            raise RequestError(f"event '{event.id}': unknown city '{p['city_id']}'", "INVALID_PARAMS")
        price, down = float(p["price_chf"]), float(p["down_payment_chf"])
        product = p.get("mortgage_product", "fixed_10y")
        month = ctx.months[s]
        rules = {r: ctx.refs.rule(r, info.canton, month[:4]) for r in RULES}
        rate = ctx.refs.lookup("mortgage_rates", "rate", ("mean", "median"), {"product": product}, period=month)
        missing = [r for r, v in rules.items() if v is None] + (["mortgage rate"] if rate is None else [])
        if missing:
            raise ScenarioError(f"event '{event.id}': reference data missing for the home purchase: {missing}")
        values = {r: v.value for r, v in rules.items()}
        mortgage0 = price - down
        r_m = (1.0 + rate.value) ** (1.0 / 12.0) - 1.0
        months_am = int(round(values["mortgage_amortise_years"] * 12))
        am_monthly = max(0.0, mortgage0 - values["mortgage_amortise_to_share"] * price) / months_am
        interest, amort, balance = self._schedule(ctx.T, s, mortgage0, r_m, am_monthly, months_am)
        spec = HomeSpec(event.id, s, month, price, down, product, rate.value, p["property_type"], p["city_id"],
                        p["rooms"], balance, am_monthly, months_am, values)
        ctx.home = spec
        mods = self._life_changes(event, ctx, s)
        mods += self._items(event, ctx, spec, rules, rate, interest, amort)
        self._price_check(event, ctx, spec, info.canton, month)
        self._assumptions(ctx, spec)
        ctx.resolve_event(event)
        return mods

    @staticmethod
    def _schedule(T: int, s: int, mortgage0: float, r_m: float, am_monthly: float, months_am: int):
        """Monthly interest, amortisation and closing balance from the purchase month on (nominal CHF)."""
        interest, amort, balance = np.zeros(T), np.zeros(T), np.zeros(T)
        open_ = mortgage0
        for t in range(s, T):
            interest[t] = r_m * open_
            amort[t] = min(am_monthly, open_) if t - s < months_am else 0.0
            open_ -= amort[t]
            balance[t] = open_
        return interest, amort, balance

    def _life_changes(self, event: EventSpec, ctx: Any, s: int) -> list[Modifier]:
        """Rent stops; the person moves into the home (context city, canton, rooms; moving cost, no new lease)."""
        p = event.params
        mods = [Modifier("remove", "rent", s, None, event_id=event.id)] if "rent" in ctx.items else []
        mods += move_modifiers(ctx, event.id, s, p["city_id"], p["rooms"], None, False)
        return mods

    def _items(self, event: EventSpec, ctx: Any, spec: HomeSpec, rules: dict, rate, interest, amort
               ) -> list[Modifier]:
        s, T = spec.start_t, ctx.T
        mortgage0 = spec.price - spec.down_payment
        mods: list[Modifier] = []

        def add(item_id: str, label: str, class_: str, kind: str, amounts: np.ndarray, to_t: int | None,
                formula: str, inputs: tuple, **kw: Any) -> None:
            item = ctx.new_item(f"{item_id}:{event.id}", label, class_, "out", kind, **kw)
            item.amounts = amounts
            lo, hi = ctx.window(s, to_t)
            item.layers.append(TraceLayer("base", lo, hi, formula, inputs))
            mods.append(Modifier("add", item.item_id, s, to_t, {"item": item}, event_id=event.id))

        if spec.down_payment > 0:
            amounts = np.zeros(T)
            amounts[s] = spec.down_payment
            inputs = (user_input("own funds (down payment)", spec.down_payment, "CHF"),
                      *(ref_input(name, rules[r]) for name, r in (
                          ("minimum own funds (equity share of the price)", "mortgage_min_equity_share"),
                          ("minimum own cash (hard equity share of the price)", "mortgage_min_hard_equity_share"),
                          ("interest rate used for the affordability check", "mortgage_imputed_rate"),
                          ("maximum cost share of gross income", "mortgage_max_cost_to_income"))))
            add("down_payment", "Down payment (own funds into the home)", "balance_flow", "schedule", amounts, s + 1,
                FORMULAS["down_payment"], inputs, no_cut=True)
        if mortgage0 > 0:
            label = PRODUCT_LABELS[spec.product]
            add("mortgage_interest", "Mortgage interest", "decision_cost", "fixed", interest, None,
                FORMULAS["mortgage_interest"],
                (user_input("mortgage (price − own funds)", mortgage0, "CHF"),
                 ref_input(f"mortgage interest rate ({label})", rate)))
        if spec.amortisation_monthly > 0:
            add("mortgage_amortisation", "Mortgage amortisation", "balance_flow", "fixed", amort, None,
                FORMULAS["mortgage_amortisation"],
                (user_input("mortgage (price − own funds)", mortgage0, "CHF"),
                 user_input("home price", spec.price, "CHF"),
                 ref_input("amortise down to this share of the price", rules["mortgage_amortise_to_share"]),
                 ref_input("amortise within", rules["mortgage_amortise_years"])))
        add("home_maintenance", "Home maintenance", "decision_cost", "fixed",
            np.full(T, spec.price * spec.rules["home_maintenance_rate"] / 12.0), None,
            FORMULAS["home_maintenance"],
            (user_input("home price", spec.price, "CHF"),
             ref_input("yearly maintenance rate", rules["home_maintenance_rate"])),
            index="price", index_base_t=s)
        return mods

    def _price_check(self, event: EventSpec, ctx: Any, spec: HomeSpec, canton: str, month: str) -> None:
        """Warn if the price per m2 is far from the reference for the place (``property_prices.csv``)."""
        area = float(ctx.cfg["home_living_area_m2"][spec.rooms])
        ref = ctx.refs.lookup("property_prices", "price_per_m2", "median", {"property_type": spec.property_type},
                              geo=geo_for(spec.city_id, canton), period=month[:4])
        if ref is None:
            return
        lo, hi = ctx.cfg["home_price_warn_ratio"]
        ratio = spec.price / area / ref.value
        if not lo <= ratio <= hi:
            ctx.warn("HOME_PRICE_FAR_FROM_REFERENCE",
                     f"event '{event.id}': the price of CHF {spec.price:,.0f} is CHF {spec.price / area:,.0f} per m2 "
                     f"for an assumed {area:g} m2; the reference median for a {spec.property_type} is CHF "
                     f"{ref.value:,.0f} per m2 (source {ref.source_id}, level {ref.fallback_level}), so your "
                     f"price is {ratio:.1f} times the reference. Please check it.")
        used = ("Home purchase price check",)
        ctx.assume(Assumption(f"typical living area of a home with {spec.rooms} rooms (to compare the price per m2)",
                              area, "m2", "placeholder", "config", None, used))
        ctx.assume(Assumption("price per m2 counted as far from the reference (lower and upper multiple)",
                              f"{lo:g} to {hi:g}", "ratio", "placeholder", "config", None, used))

    def _assumptions(self, ctx: Any, spec: HomeSpec) -> None:
        used = ("Mortgage interest", "Home maintenance")
        for name, value, used_in in (
                ("purchase costs (notary, land register)", "not included", ("Down payment (own funds into the home)",)),
                ("tax effects of owning (imputed rental value, mortgage interest deduction)", "not included", used),
                ("mortgage interest rate over the horizon", "held constant at the purchase-month rate, no renewal "
                                                          "risk", ("Mortgage interest",)),
                ("lending value and source of own funds", "lending value = price; own funds all cash",
                 ("Mortgage amortisation",))):
            ctx.assume(Assumption(name, value, "", "placeholder", "config", None, used_in))
