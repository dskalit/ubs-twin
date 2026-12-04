"""``start_job`` (plan 03 §4.2)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from fintwin.engine.errors import ScenarioError
from fintwin.engine.items import LifestyleChange, SalarySpec
from fintwin.engine.refs import canton_region, city_info, geo_for
from fintwin.engine.trace import (FORMULAS, TraceInput, TraceLayer, profile_input, published_inputs, ref_input,
                                  user_input)
from fintwin.events.base import EventSpec, Modifier, ValidationContext
from fintwin.events.move import move_modifiers
from fintwin.reference.catalog import GeoKey

TERTIARY = ("bachelor_uas", "bachelor_uni", "master_uas", "master_uni", "phd")
GRADUATE = "graduate"


class StartJobTemplate:
    id = "start_job"

    def validate(self, params: dict, ctx: ValidationContext) -> dict:
        return params

    def compile(self, event: EventSpec, ctx: Any) -> list[Modifier]:
        p = event.params
        s = event.start_t
        cur = ctx.context_at(s)
        slot = ctx.next_job_slot()
        city_id = p.get("city_id") or cur.city_id
        info = city_info(city_id)
        canton = info.canton if info else cur.canton
        region = info.great_region if info else canton_region(cur.canton)
        relocate = bool(p.get("relocate", False)) and city_id is not None and city_id != cur.city_id
        keep = bool(p.get("keep_current_income", False))
        workload = float(p.get("workload_pct", 100))
        mods: list[Modifier] = [Modifier("remove", i.item_id, s, None, event_id=event.id)
                                for i in ctx.active_items(s, kind="salary", include_paused=True)]
        if not keep:
            mods += [Modifier("remove", i.item_id, s, None, event_id=event.id)
                     for i in ctx.active_items(s, include_paused=True) if i.group == "current"]
        mods += [Modifier("remove", i.item_id, s, None, event_id=event.id)
                 for i in ctx.active_items(s, class_="decision_cost") if i.category is not None]
        if relocate:
            mods += move_modifiers(ctx, event.id, s, city_id, None, None, True)
        mods.append(Modifier("set_context", None, s, None,
                             {"changes": {"employment_mode": "employed", "workload_pct": workload}},
                             event_id=event.id))
        item = self._salary_item(event, ctx, slot, workload, city_id, canton, region)
        mods.append(Modifier("add", item.item_id, s, None, {"item": item}, event_id=event.id))
        ctx.lifestyle.append(LifestyleChange(s, item.item_id, keep, event.id))
        ctx.resolve_event(event)
        return mods

    # -- salary distribution ------------------------------------------------------------------------
    def _salary_item(self, event: EventSpec, ctx: Any, slot: str, workload: float, city_id: str | None,
                     canton: str, region: str | None):
        p, s, T = event.params, event.start_t, ctx.T
        mu, sigma = np.zeros(T), np.zeros(T)
        known = p.get("known_gross_annual_salary_chf")
        wl = np.full(T, workload / 100.0)
        if p["occupation_id"] == GRADUATE:
            try:
                kind, layers = "graduate", self._graduate(event, ctx, mu, sigma, region, workload)
            except ScenarioError:
                if known is None:
                    raise
                kind, layers = "graduate", []  # a known offer needs no reference: it then stays flat
                mu[:], sigma[:] = 0.0, 0.0
        else:
            kind, layers = "occupation", self._occupation(event, ctx, mu, sigma, city_id, canton, known is not None)
        if known is not None:
            kind, layers = "known", self._known(known, mu, sigma, wl, s, workload, layers)
        item = ctx.new_item(f"salary:{event.id}", f"Salary: {event.label}", "income", "in", "salary", group=slot)
        item.salary = SalarySpec(slot=slot, mu_ln=mu, sigma_ln=sigma, workload=wl, netpays=[],
                                 netpay_idx=np.zeros(T, dtype=int), anchor_t=s if known is not None else 0,
                                 known=known is not None, start_t=s, event_id=event.id)
        formula = FORMULAS[f"salary_{kind}"]
        for from_t, to_t, inputs in layers:
            item.layers.append(TraceLayer("base", from_t, to_t, formula, inputs))
        return item

    def _known(self, known: float, mu: np.ndarray, sigma: np.ndarray, wl: np.ndarray, s: int, workload: float,
               ref_layers: list):
        """A known offer fixes the salary at the start; later it follows the job's reference pay progression
        at the offer's position in the reference range (plan 03 §4.2).

        On entry ``mu``/``sigma`` hold the reference log-salary (FTE) of the job, or zeros if there is none.
        The model draws one z per job, log G(t) = mu(t) + sigma(t)·z, so the offer pins
        z* = (ln(offer at 100 %) − mu(s)) / sigma(s) and the path is ln(offer) + Δmu(t) + Δsigma(t)·z*,
        without salary uncertainty. The offer is the actual gross of the job: not scaled by the workload.
        """
        has_ref = bool(ref_layers) and sigma[s] > 0
        fte = max(known, 1.0) / max(workload / 100.0, 0.01)
        z = float(np.clip((math.log(fte) - mu[s]) / sigma[s], -self.Z_CAP, self.Z_CAP)) if has_ref else 0.0
        step = (mu - mu[s]) + (sigma - sigma[s]) * z if has_ref else np.zeros_like(mu)
        mu[:] = math.log(max(known, 1.0)) + step
        sigma[:] = 0.0
        wl[:] = 1.0  # the offer is the actual gross salary of the job (not scaled by workload)
        T = len(mu)
        inputs = [user_input("your offered gross salary", float(known), "CHF/year")]
        if has_ref:
            inputs.append(TraceInput("your offer's position in the typical pay range (0 = median)", round(z, 2),
                                     "standard deviations", "rule"))
            inputs += [i for _, _, ins in ref_layers for i in ins if i.origin != "user"]
            if float(step[T - 1]) != 0.0:
                inputs.append(TraceInput("pay progression of the job until the end (reference)",
                                         round(float(np.exp(step[T - 1]) - 1.0), 4), "fraction", "rule"))
        return [(s, T, tuple(dict.fromkeys(inputs)))]

    #: an offer far outside the reference range does not extrapolate the progression further than this
    Z_CAP = 3.0

    def _graduate(self, event: EventSpec, ctx: Any, mu: np.ndarray, sigma: np.ndarray, region: str | None,
                  workload: float):
        s, T = event.start_t, ctx.T
        cfg = ctx.cfg["graduate_years_after"]
        degree, note = self._degree(event, ctx)
        field = ctx.context_at(s).field_id or "all"
        dists = []
        for years in (cfg["first"], cfg["second"]):
            dist = ctx.refs.distribution("salaries_graduates", "gross_annual_salary_fte",
                                         {"degree_level": degree, "field_id": field, "years_after": str(years)})
            if dist is None:
                dists.append(None)
                continue
            up = ctx.refs.uprate(dist.refs[0], ctx.start_month, "wage")
            dists.append((dist, up))
        if dists[0] is None:
            raise ScenarioError(f"event '{event.id}': no graduate salary data for degree {degree}, field {field}")
        factor, region_inputs = ctx.regional_wage_factor(region)
        (d1, up1), second = dists
        mu1 = d1.mu + math.log(up1.uprating_factor) + math.log(factor)
        mu5, s5 = (mu1, d1.sigma) if second is None else (
            second[0].mu + math.log(second[1].uprating_factor) + math.log(factor), second[0].sigma)
        ramp = cfg["ramp_months"]
        w = np.clip((np.arange(T) - s) / ramp, 0.0, 1.0)
        mu[:] = mu1 + (mu5 - mu1) * w
        sigma[:] = d1.sigma + (s5 - d1.sigma) * w
        inputs: list[TraceInput] = [ref_input(f"graduate salary, {cfg['first']} year after graduation "
                                              f"({degree}, {field}), median", up1)]
        if second is not None:
            inputs.append(ref_input(f"graduate salary, {cfg['second']} years after graduation, median",
                                    second[1]))
        inputs.append(ref_input("salary spread (log sd), 1 year after", d1.refs[0], value=d1.sigma, unit="ratio",
                                quality=d1.quality))
        for dist_i, years in ((d1, cfg["first"]), (None if second is None else second[0], cfg["second"])):
            if dist_i is not None:
                inputs += published_inputs(f"graduate salary, {years} {'year' if years == 1 else 'years'} "
                                           "after graduation", dist_i)
        inputs += list(region_inputs)
        inputs.append(user_input("workload", workload, "%"))
        if note:
            inputs.append(profile_input("degree", note, ""))
        return [(s, T, tuple(inputs))]

    def _degree(self, event: EventSpec, ctx: Any) -> tuple[str, str]:
        """Degree level of a graduate job (plan 03 §4.2) and a note for the trace."""
        edu = ctx.context_at(event.start_t)
        if edu.education_completed in TERTIARY:
            return edu.education_completed, f"{edu.education_completed} (completed)"
        if edu.education_in_progress in TERTIARY:
            return edu.education_in_progress, f"{edu.education_in_progress} (in progress, assumed completed by start)"
        default = ctx.cfg["graduate_default_degree"]
        ctx.warn("DEGREE_ASSUMED", f"event '{event.id}': no tertiary degree found for a graduate job; "
                                   f"{default} assumed")
        return default, f"{default} (assumed)"

    def _occupation(self, event: EventSpec, ctx: Any, mu: np.ndarray, sigma: np.ndarray,
                    city_id: str | None, canton: str, optional: bool = False):
        """Reference salary of an occupation by age band. ``optional`` (a known offer): no data → no layers."""
        s, T = event.start_t, ctx.T
        occ = event.params["occupation_id"]
        geo = geo_for(city_id, canton) if city_id else GeoKey("canton", canton)
        bands = ctx.cfg["occupation_age_bands"]
        layers, cache = [], {}
        t = s
        while t < T:
            band = next((lab for lo, hi, lab in bands if lo <= ctx.age_at(t) <= hi), "all")
            end = t + 1
            while end < T and next((lab for lo, hi, lab in bands if lo <= ctx.age_at(end) <= hi), "all") == band:
                end += 1
            if band not in cache:
                try:
                    cache[band] = self._distribution(ctx, occ, band, geo, event.id)
                except ScenarioError:
                    if not optional:
                        raise
                    mu[:], sigma[:] = 0.0, 0.0
                    return []
            dist, up, shift = cache[band]
            mu[t:end] = dist.mu + math.log(12.0) + math.log(up.uprating_factor)
            sigma[t:end] = dist.sigma
            inputs = (ref_input(f"gross monthly salary of {occ.replace('_', ' ')} (FTE, median)", up),
                      ref_input("salary spread (log sd)", dist.refs[0], value=dist.sigma, unit="ratio",
                                quality=dist.quality),
                      *published_inputs(f"{occ.replace('_', ' ')}, gross monthly salary, FTE", dist),
                      user_input("workload", float(event.params.get("workload_pct", 100)), "%"))
            layers.append((t, end, inputs))
            t = end
        return layers

    @staticmethod
    def _distribution(ctx: Any, occ: str, band: str, geo: GeoKey, event_id: str):
        dist = ctx.refs.distribution("salaries_occupations", "gross_monthly_salary_fte",
                                     {"occupation_id": occ, "age_band": band}, geo=geo, drop=("age_band",))
        if dist is None:
            raise ScenarioError(f"event '{event_id}': no salary data for occupation '{occ}'")
        return dist, ctx.refs.uprate(dist.refs[0], ctx.start_month, "wage", drop=("age_band",)), 0
