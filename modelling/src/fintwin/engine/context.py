"""Per-month context of a branch (plan 03 §5.1) and the reference lookups of context-dependent costs
(rent, health insurance, transport; plan 03 §7.3)."""

from __future__ import annotations

from dataclasses import dataclass, fields, replace
from typing import Any, Protocol

from fintwin.engine.config import load_engine_config
from fintwin.engine.refs import Refs, city_info, geo_for
from fintwin.engine.trace import TraceInput, ref_input
from fintwin.reference import catalog


@dataclass(frozen=True)
class Context:
    """Where and how the person lives and works in one month."""

    city_id: str | None
    canton: str
    great_region: str | None
    country: str
    adults: int
    children: int
    housing_rooms: str
    age: int
    employment_mode: str  # student | employed | doctoral (paid, fixed-term) | not_working
    education_completed: str
    education_in_progress: str | None
    field_id: str | None
    workload_pct: float
    lease_premium: float = 0.0  # new-lease premium on rent after a move (fraction), 0 = existing lease
    lease_event: str | None = None

    def evolve(self, changes: dict[str, Any]) -> Context:
        valid = {f.name for f in fields(self)}
        bad = set(changes) - valid
        if bad:
            raise KeyError(f"unknown context fields {sorted(bad)}")
        return replace(self, **changes)


@dataclass(frozen=True)
class ContextChange:
    """``changes`` apply from month ``from_t`` on (``seq`` orders changes with the same month); with
    ``only_if`` they apply only if the context at that moment has these values."""

    from_t: int
    seq: int
    changes: tuple[tuple[str, Any], ...]
    only_if: tuple[tuple[str, Any], ...] = ()


def age_group(age: int) -> str:
    for lo, hi, label in load_engine_config()["health_age_groups"]:
        if lo <= age <= hi:
            return label
    return "adult_26_plus"


@dataclass(frozen=True)
class ContextRefResult:
    """Reference amount of a context cost at ``start_month`` prices (CHF/month) with its trace inputs."""

    value: float
    inputs: tuple[TraceInput, ...]
    formula_suffix: str = ""
    reference_label: str = ""


class ContextRef(Protocol):
    """How one context-cost category depends on the context."""

    category: str

    def key(self, ctx: Context) -> tuple: ...

    def resolve(self, ctx: Context, refs: Refs, start_month: str) -> ContextRefResult | None: ...


class RentRef:
    category = "rent"

    def key(self, ctx: Context) -> tuple:
        return (ctx.city_id, ctx.canton, ctx.housing_rooms, ctx.lease_premium)

    def resolve(self, ctx: Context, refs: Refs, start_month: str) -> ContextRefResult | None:
        ref = refs.lookup("rents", "net_rent_monthly", ("median", "mean"), {"rooms": ctx.housing_rooms},
                          geo=geo_for(ctx.city_id, ctx.canton))
        if ref is None:
            return None
        up = refs.uprate(ref, start_month, "cpi")
        value = up.value
        inputs = [ref_input(f"reference rent ({_where(ctx)}, {ctx.housing_rooms}, {up.stat})", up)]
        suffix = ""
        if ctx.lease_premium > 0:
            value *= 1.0 + ctx.lease_premium
            prem = refs.rule("new_lease_premium", ctx.canton)
            inputs.append(ref_input("new-lease premium", prem, value=ctx.lease_premium, unit="fraction")
                          if prem is not None else TraceInput("new-lease premium", ctx.lease_premium,
                                                              "fraction", "rule"))
            suffix = " × (1 + new-lease premium)"
        return ContextRefResult(value, tuple(inputs), suffix, "reference rent")


class HealthRef:
    category = "health_insurance"

    def key(self, ctx: Context) -> tuple:
        info = city_info(ctx.city_id)
        return (ctx.canton, info.premium_region if info else "all", age_group(ctx.age), ctx.adults, ctx.children)

    def resolve(self, ctx: Context, refs: Refs, start_month: str) -> ContextRefResult | None:
        defaults = catalog.load_config_file("profile_defaults")["health_deductible_chf"]
        info = city_info(ctx.city_id)
        region = info.premium_region if info else "all"
        person = age_group(ctx.age)
        other = "adult_26_plus" if person == "child_0_18" else person
        members = [(person, 1)] + ([(other, ctx.adults - 1)] if ctx.adults > 1 else []) + (
            [("child_0_18", ctx.children)] if ctx.children else [])
        total, inputs = 0.0, []
        for group, count in members:
            deductible = defaults["child"] if group == "child_0_18" else (
                defaults["young_adult"] if group.startswith("young") else defaults["adult"])
            ref = refs.lookup("health_insurance", "premium_monthly", "mean",
                              {"canton": ctx.canton, "premium_region": region, "age_group": group,
                               "deductible_chf": str(deductible), "insurance_model": "standard"})
            if ref is None:
                return None
            up = refs.uprate(ref, start_month, "cpi")
            total += up.value * count
            inputs.append(ref_input(f"premium {group} × {count} (canton {ctx.canton}, deductible {deductible})",
                                    up, value=up.value * count))
        return ContextRefResult(total, tuple(inputs), "", "reference premium")


class TransportRef:
    category = "transport"

    def key(self, ctx: Context) -> tuple:
        return (ctx.city_id, ctx.canton)

    def resolve(self, ctx: Context, refs: Refs, start_month: str) -> ContextRefResult | None:
        ref = refs.lookup("transport", "price", ("value", "mean"), {"product": "local_monthly"},
                          geo=geo_for(ctx.city_id, ctx.canton))
        if ref is None:
            return None
        up = refs.uprate(ref, start_month, "cpi")
        value = up.value / 12.0 if "year" in up.unit else up.value
        return ContextRefResult(value, (ref_input(f"reference local transport pass ({_where(ctx)})", up),),
                                "", "reference transport price")


def _where(ctx: Context) -> str:
    return ctx.city_id or ctx.canton


CONTEXT_REFS: dict[str, ContextRef] = {r.category: r for r in (RentRef(), HealthRef(), TransportRef())}  # type: ignore[misc]
