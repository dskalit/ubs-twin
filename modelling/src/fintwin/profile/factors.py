"""Personal factors (plan 01 §6): the person's level relative to the reference value of their context."""

from __future__ import annotations

import numpy as np

from fintwin.profile.models import Context, FactorReference, PersonalFactor, Warning_
from fintwin.profile.posterior import NIG
from fintwin.profile.priors import priors_config
from fintwin.reference import catalog
from fintwin.reference.lookup import RefValue, lookup, value_at
from fintwin.reference.tables import worst_quality

FALLBACK_ORDER = ("exact", "city", "canton", "region", "country", "wildcard")
FACTOR_TABLES = ("rents", "health_insurance", "transport")


def _geo(context: Context) -> catalog.GeoKey:
    if context.city_id:
        return catalog.GeoKey("city", context.city_id)
    return catalog.GeoKey("canton", context.canton)


def age_group(age: int) -> str:
    """Premium age group of the health-insurance table."""
    if age <= 18:
        return "child_0_18"
    return "young_adult_19_25" if age <= 25 else "adult_26_plus"


def _uprated(ref: RefValue, as_of_month: str) -> RefValue:
    return value_at(ref, as_of_month, "cpi")


def _rent_reference(context: Context, as_of_month: str) -> tuple[RefValue, list[Warning_]]:
    ref = lookup("rents", "net_rent_monthly", ["median", "mean"], {"rooms": context.housing_rooms},
                 _geo(context), period=as_of_month[:4])
    return _uprated(ref, as_of_month), []


def _health_reference(context: Context, as_of_month: str) -> tuple[RefValue, list[Warning_]]:
    from fintwin.profile.questionnaire import city_record

    defaults = catalog.load_config_file("profile_defaults")["health_deductible_chf"]
    deductible = {"child_0_18": defaults["child"], "young_adult_19_25": defaults["young_adult"],
                  "adult_26_plus": defaults["adult"]}
    members = {"adult_26_plus": context.household.adults - 1, "child_0_18": context.household.children}
    members[age_group(context.age)] = members.get(age_group(context.age), 0) + 1
    keys = {"canton": context.canton, "insurance_model": "standard"}
    row = city_record(context.city_id) if context.city_id else None
    if row is not None:
        keys["premium_region"] = row["premium_region"]
    refs: list[RefValue] = []
    total = 0.0
    for group in sorted(members):
        if members[group] <= 0:
            continue
        ref = lookup("health_insurance", "premium_monthly", "mean",
                     {**keys, "age_group": group, "deductible_chf": str(deductible[group])}, period=as_of_month[:4])
        ref = _uprated(ref, as_of_month)
        refs.append(ref)
        total += members[group] * ref.value
    first = refs[0]
    resolved = {k: v for k, v in first.keys_dict().items() if k not in ("age_group", "deductible_chf")}
    resolved["members"] = ",".join(f"{g}:{members[g]}" for g in sorted(members) if members[g] > 0)
    resolved["deductible_chf"] = ",".join(f"{g}:{deductible[g]}" for g in sorted(members) if members[g] > 0)
    combined = RefValue(
        value=total, unit=first.unit, table=first.table, metric=first.metric, stat=first.stat, period=first.period,
        source_id="+".join(sorted({r.source_id for r in refs})), quality=worst_quality([r.quality for r in refs]),
        fallback_level=max((r.fallback_level for r in refs), key=FALLBACK_ORDER.index),
        resolved_keys=tuple(sorted(resolved.items())),
        warnings=tuple(sorted({w for r in refs for w in r.warnings})),
        note=" | ".join(dict.fromkeys(r.note for r in refs if r.note)))
    note = Warning_(code="ASSUMPTION", category="health_insurance", message=(
        f"no deductible question yet: assumed CHF {defaults['adult']} for adults and young adults and CHF "
        f"{defaults['child']} for children; other adults in the household assumed to be 26 or older"))
    return combined, [note]


def _transport_reference(context: Context, as_of_month: str) -> tuple[RefValue, list[Warning_]]:
    ref = lookup("transport", "price", "value", {"product": "local_monthly"}, _geo(context), period=as_of_month[:4])
    return _uprated(ref, as_of_month), []


_REFERENCE = {"rents": _rent_reference, "health_insurance": _health_reference, "transport": _transport_reference}


def compute_factors(
    streams: dict[str, NIG], reference_tables: dict[str, str], context: Context, as_of_month: str,
    rng: np.random.Generator,
) -> tuple[dict[str, PersonalFactor | None], list[Warning_]]:
    """Personal factor of every ``context_cost`` category (``reference_tables``: category -> table).

    ``factor_s = mu_s / reference`` for ``S`` draws ``mu_s`` of the posterior mean (stream
    ``profile.factors``), stored as mean and 90 % interval, clamped to the configured range. A reference
    that cannot be resolved gives ``None`` and a ``REFERENCE_MISSING`` warning.
    """
    cfg = priors_config()
    draws = int(cfg["draws"]["value"])
    low, high = cfg["factor_clamp"]["min"], cfg["factor_clamp"]["max"]
    result: dict[str, PersonalFactor | None] = {}
    warnings: list[Warning_] = []
    for category, table in reference_tables.items():
        mu = streams[category].sample(rng, draws)[0]  # drawn first so the stream does not depend on lookups
        try:
            ref, notes = _REFERENCE[table](context, as_of_month)
        except (catalog.ReferenceMissing, KeyError) as exc:
            warnings.append(Warning_(code="REFERENCE_MISSING", category=category, message=(
                f"no reference value for {table} ({exc}); no personal factor, the engine keeps your own amount "
                "while your context is unchanged")))
            result[category] = None
            continue
        warnings += [Warning_(code=c, category=category, message=m) for c, m in ref.warnings] + notes
        factors = mu / ref.value
        value, lo, hi = float(factors.mean()), *(float(q) for q in np.quantile(factors, [0.05, 0.95]))
        clamped = [min(max(x, low), high) for x in (value, lo, hi)]
        if clamped != [value, lo, hi]:
            warnings.append(Warning_(code="FACTOR_CLAMPED", category=category, message=(
                f"personal factor {value:.2f} (90% interval {lo:.2f} to {hi:.2f}) clamped to [{low}, {high}]")))
        result[category] = PersonalFactor(
            value=clamped[0], ci90=[clamped[1], clamped[2]],
            reference=FactorReference(table=ref.table, metric=ref.metric, stat=ref.stat, keys=ref.keys_dict(),
                                      value_chf=ref.value, source_id=ref.source_id, fallback_level=ref.fallback_level,
                                      quality=ref.quality))
    return result, warnings
