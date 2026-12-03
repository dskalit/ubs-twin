"""``build_profile``: orchestration of plan 01 (ingest -> categorise -> monthly -> peer group -> posteriors ->
factors -> questionnaire -> confidence -> schema validation)."""

from __future__ import annotations

import functools
import json
import os
from dataclasses import dataclass
from typing import Any

import numpy as np
from jsonschema import Draft202012Validator

from fintwin.profile import factors as factors_mod
from fintwin.profile.categorise import CategorySpec, category_map, other_spec
from fintwin.profile.confidence import compute_confidence
from fintwin.profile.errors import ProfileInputError
from fintwin.profile.ingest import ProfileInputs
from fintwin.profile.models import (
    SCHEMA_VERSION,
    Category,
    Confidence,
    EventSummary,
    History,
    NIG as NIGModel,
    OccurrencePosterior,
    PeerGroup,
    Profile,
    StreamSummary,
    Warning_,
)
from fintwin.profile.monthly import MonthlyData, Prepared, month_index, prepare_ledger
from fintwin.profile.posterior import NIG, BetaBernoulli, CategoryPosterior
from fintwin.profile.priors import (
    PeerGroupPriors,
    PeerPriors,
    default_event_prior,
    default_stream_prior,
    load_peer_priors,
    priors_config,
)
from fintwin.profile.questionnaire import Resolved, resolve
from fintwin.reference import catalog
from fintwin.rng import named_stream

STRICT_ENV = "FINTWIN_PROFILE_STRICT"


class ProfileSchemaError(ValueError):
    """The built profile does not validate against ``contracts/profile.schema.json`` (a bug, not user input)."""


@functools.lru_cache(maxsize=1)
def _validator() -> Draft202012Validator:
    with (catalog.repo_root() / "contracts" / "profile.schema.json").open(encoding="utf-8") as fh:
        return Draft202012Validator(json.load(fh))


def schema_errors(document: dict[str, Any]) -> list[str]:
    """Messages of all violations of ``profile.schema.json`` (empty list = valid)."""
    return [f"{'/'.join(map(str, e.path))}: {e.message}" for e in _validator().iter_errors(document)]


def _nig_model(nig: NIG) -> NIGModel:
    return NIGModel(mu=nig.mu, kappa=nig.kappa, alpha=nig.alpha, beta=nig.beta)


def _stream(spec: CategorySpec, group: PeerGroupPriors, values: np.ndarray | None
            ) -> tuple[CategoryPosterior, Category]:
    prior_row = group.streams.get(spec.model_category) or default_stream_prior()
    prior = prior_row.nig()
    post = prior if values is None else prior.update(values)
    lo, hi = post.ci90()
    summary = StreamSummary(mean_chf=post.mean, ci90_chf=[lo, hi], noise_sd_chf=post.noise_sd,
                            posterior=_nig_model(post))
    category = _category(spec, 0 if values is None else int(values.size), post.prior_weight(prior), summary, None)
    return CategoryPosterior(spec.model_category, spec.sign, "stream", stream=post), category


def _event(spec: CategorySpec, group: PeerGroupPriors, priors: PeerPriors, values: np.ndarray,
           calendar: np.ndarray) -> tuple[CategoryPosterior, Category]:
    cat = spec.model_category
    prior = group.events.get(cat) or default_event_prior()
    occurred = values > 0
    # plan 01 §4.3: population eligible months plus the calendar months of the person's own occurrences
    eligible = tuple(sorted(set(priors.eligible_months(cat)) | {int(m) for m in calendar[occurred]}))
    mask = np.isin(calendar, eligible)  # every occurrence is in an eligible month by construction
    occurrence = BetaBernoulli(prior.a0, prior.b0).update(int(occurred.sum()), int(mask.sum()))
    size = prior.size_nig().update(np.log(values[occurred]))
    lo, hi = occurrence.ci90()
    summary = EventSummary(
        probability=occurrence.mean, probability_ci90=[lo, hi], eligible_months=list(eligible),
        size_median_chf=size.size_median(), size_mean_chf=size.size_mean(),
        occurrence_posterior=OccurrencePosterior(a=occurrence.a, b=occurrence.b), size_posterior=_nig_model(size))
    weight = (prior.a0 + prior.b0) / occurrence.strength
    category = _category(spec, int(mask.sum()), weight, None, summary)
    post = CategoryPosterior(cat, spec.sign, "event", occurrence=occurrence, size=size, eligible_months=tuple(eligible))
    return post, category


def _category(spec: CategorySpec, observed: int, weight: float, stream: StreamSummary | None,
              event: EventSummary | None) -> Category:
    return Category(
        category=spec.model_category, label=spec.label, ledger_categories=list(spec.ledger_categories),
        class_=spec.class_, model=spec.model, direction=spec.direction, flexible=spec.flexible,
        months_observed=observed, prior_weight=min(max(weight, 0.0), 1.0), stream=stream, event=event,
        personal_factor=None)


def _specs(prepared: Prepared) -> list[CategorySpec]:
    """Category map plus the unknown ledger categories found in the complete months (plan 01 §3.2)."""
    cfg = priors_config()["unknown_category"]
    specs = list(category_map())
    monthly = prepared.monthly
    for name in sorted(prepared.other_names):
        values = monthly.values.get(name)
        if values is None:
            continue
        share = float((values > 0).mean())
        specs.append(other_spec(name, prepared.other_names[name], share >= cfg["stream_share"]))
    return specs


def _as_of_month(monthly: MonthlyData, prepared: Prepared, history_end_month: str | None) -> str:
    if monthly.as_of_month:
        return monthly.as_of_month
    candidates = [m for m in (prepared.as_of_date[:7] if prepared.as_of_date else None, history_end_month) if m]
    if not candidates:
        raise ProfileInputError("no transactions and no as_of_date: cannot tell which month the profile is for")
    return min(candidates)


def _dedupe(warnings: list[Warning_]) -> list[Warning_]:
    unique = {(w.code, w.message, w.category or ""): w for w in warnings}
    return [unique[k] for k in sorted(unique)]


@dataclass
class _Context:
    """Everything between the ledger and the posteriors."""

    prepared: Prepared
    as_of_month: str
    warnings: list[Warning_]
    resolved: Resolved
    group: PeerGroupPriors
    level: str


def _context(inputs: ProfileInputs, as_of_date: str | None, history_end_month: str | None,
             priors: PeerPriors) -> _Context:
    """ingest -> categorise -> monthly -> questionnaire -> peer group."""
    window = priors_config()["complete_month"]
    prepared = prepare_ledger(inputs.transactions, as_of_date or inputs.as_of_date, history_end_month,
                              window["first_day_max"], window["last_day_min"])
    monthly = prepared.monthly
    as_of_month = _as_of_month(monthly, prepared, history_end_month)
    warnings = list(prepared.warnings)
    if monthly.n < 3:
        warnings.append(Warning_(code="INSUFFICIENT_HISTORY", message=(
            f"only {monthly.n} complete month(s) of transactions: peer priors dominate the profile")))
    ledger = prepared.ledger
    net = float(ledger.loc[ledger["month_idx"] <= month_index(as_of_month), "amount"].sum())
    resolved = resolve(inputs, as_of_month, net)
    warnings += resolved.warnings
    group, level = priors.select(resolved.context.employment.status, resolved.context.age)
    if level == "all":
        warnings.append(Warning_(code="PEER_GROUP_FALLBACK", message=(
            "too few peers with your employment status: the whole population is used as the peer group")))
    return _Context(prepared, as_of_month, warnings, resolved, group, level)


def _posteriors(ctx: _Context, priors: PeerPriors) -> tuple[list[CategorySpec], list[CategoryPosterior], list[Category]]:
    """A posterior for every category of the map (and unknown categories found in the ledger)."""
    monthly = ctx.prepared.monthly
    calendar = np.array([int(m[5:]) for m in monthly.months], dtype=int)
    specs = _specs(ctx.prepared)
    posts: list[CategoryPosterior] = []
    categories: list[Category] = []
    for spec in specs:
        cat = spec.model_category
        if spec.model == "stream":
            values = monthly.values.get(cat)
            if values is None and monthly.n == 0 and cat in ctx.resolved.observations:
                values = np.array([ctx.resolved.observations[cat]])
            elif values is None and monthly.n > 0:  # absent category: n zero observations (plan 01 §3.3)
                values = np.zeros(monthly.n)
                ctx.warnings.append(Warning_(code="CATEGORY_NOT_OBSERVED", category=cat, message=(
                    f"no {cat} transactions in the ledger: counted as zero in all {monthly.n} month(s)")))
            post, category = _stream(spec, ctx.group, values)
        else:
            values = monthly.values.get(cat, np.zeros(monthly.n))
            post, category = _event(spec, ctx.group, priors, values, calendar)
        posts.append(post)
        categories.append(category)
    return specs, posts, categories


def _factors_and_confidence(ctx: _Context, specs: list[CategorySpec], posts: list[CategoryPosterior],
                            categories: list[Category]) -> tuple[list[Category], Confidence]:
    cfg = priors_config()
    tables = {s.model_category: s.reference_table for s in specs if s.class_ == "context_cost" and s.reference_table}
    seed = int(cfg["profile_seed"]["value"])
    personal, notes = factors_mod.compute_factors(
        {p.category: p.stream for p in posts if p.stream is not None and p.category in tables}, tables,
        ctx.resolved.context, ctx.as_of_month, named_stream(seed, "profile.factors"))
    ctx.warnings += notes
    categories = [c.model_copy(update={"personal_factor": personal.get(c.category)}) for c in categories]
    horizon = cfg["confidence"]
    confidence = compute_confidence(posts, seed, int(cfg["draws"]["value"]), float(cfg["size_cap_z"]["value"]),
                                    int(horizon["horizon_months"]), int(horizon["projection_months"]))
    return categories, confidence


def build_profile(
    inputs: ProfileInputs | str,
    *,
    as_of_date: str | None = None,
    history_end_month: str | None = None,
    peer_priors: PeerPriors | None = None,
    strict: bool | None = None,
) -> Profile:
    """Build the profile of one person (plan 01 §9).

    ``inputs`` is a :class:`ProfileInputs` (or a synthetic profile id). ``as_of_date`` (``YYYY-MM-DD``)
    overrides the reference date of the inputs, ``history_end_month`` drops every transaction after that
    month first, ``peer_priors`` replaces ``config/peer_priors.json`` (calibration backtest). With
    ``strict`` (default: env ``FINTWIN_PROFILE_STRICT=1``) a schema violation raises
    :class:`ProfileSchemaError`; otherwise it is added to the warnings. Deterministic: no clock, seeds from
    ``priors.json``.
    """
    if isinstance(inputs, str):
        inputs = ProfileInputs.from_dataset(inputs)
    priors = peer_priors or load_peer_priors()
    ctx = _context(inputs, as_of_date, history_end_month, priors)
    specs, posts, categories = _posteriors(ctx, priors)
    categories, confidence = _factors_and_confidence(ctx, specs, posts, categories)
    monthly, group = ctx.prepared.monthly, ctx.group
    profile = Profile(
        schema_version=SCHEMA_VERSION, profile_id=inputs.profile_id, display_name=inputs.display_name,
        source=inputs.source, as_of_month=ctx.as_of_month,
        history=History(first_month=monthly.months[0] if monthly.months else None,
                        last_month=monthly.months[-1] if monthly.months else None, months_used=monthly.n,
                        transactions_used=monthly.transactions_used, dropped_months=monthly.dropped_months),
        state=ctx.resolved.state, context=ctx.resolved.context, categories=categories, goals=ctx.resolved.goals,
        preferences=ctx.resolved.preferences,
        peer_group=PeerGroup(key=group.key, employment_status=group.employment_status, age_band=group.age_band,
                             size=max(group.size, 1), fallback_level=ctx.level),
        confidence=confidence, warnings=_dedupe(ctx.warnings))
    return _checked(profile, strict)


def _checked(profile: Profile, strict: bool | None) -> Profile:
    problems = schema_errors(profile.to_json_dict())
    if not problems:
        return profile
    if strict if strict is not None else os.environ.get(STRICT_ENV) == "1":
        raise ProfileSchemaError("profile violates profile.schema.json: " + "; ".join(problems[:5]))
    note = Warning_(code="SCHEMA_INVALID", message="profile violates profile.schema.json: " + "; ".join(problems[:3]))
    return profile.model_copy(update={"warnings": _dedupe([*profile.warnings, note])})
