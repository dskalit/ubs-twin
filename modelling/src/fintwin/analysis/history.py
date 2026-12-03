"""Projected profile after more months of data (plan 01 §8.4, used by plan 04 §5 ``more_history_6m``).

Every posterior gets pseudo-observations at its own mean: NIG ``kappa + k``, ``alpha + k/2``,
``beta + (k/2) beta/(alpha-1)``; Beta ``months * share_eligible`` pseudo eligible months at the mean rate.
Posterior means stay unchanged, only the uncertainty shrinks; this is the *expected* posterior, an
approximation (same as the projected confidence of the profile). Uses ``CategoryPosterior.after_more_months``.
"""

from __future__ import annotations

from fintwin.profile.models import Category, Profile
from fintwin.profile.posterior import NIG, BetaBernoulli, CategoryPosterior


def _nig(m) -> NIG:
    return NIG(m.mu, m.kappa, m.alpha, m.beta)


def _posterior(cat: Category) -> CategoryPosterior:
    sign = 1 if cat.direction == "in" else -1
    if cat.model == "stream":
        return CategoryPosterior(cat.category, sign, "stream", stream=_nig(cat.stream.posterior))
    ev = cat.event
    return CategoryPosterior(cat.category, sign, "event",
                             occurrence=BetaBernoulli(ev.occurrence_posterior.a, ev.occurrence_posterior.b),
                             size=_nig(ev.size_posterior), eligible_months=tuple(ev.eligible_months))


def projected_profile(profile: Profile, months: float = 6) -> Profile:
    """Copy of ``profile`` whose stream and event posteriors are those expected after ``months`` more months."""
    out = profile.model_copy(deep=True)
    for cat in out.categories:
        if cat.model == "stream" and cat.stream is not None:
            p = _posterior(cat).after_more_months(months).stream
            cat.stream.posterior = type(cat.stream.posterior)(mu=p.mu, kappa=p.kappa, alpha=p.alpha, beta=p.beta)
        elif cat.model == "event" and cat.event is not None:
            p = _posterior(cat).after_more_months(months)
            ev = cat.event
            ev.occurrence_posterior = type(ev.occurrence_posterior)(a=p.occurrence.a, b=p.occurrence.b)
            ev.size_posterior = type(ev.size_posterior)(mu=p.size.mu, kappa=p.size.kappa, alpha=p.size.alpha,
                                                       beta=p.size.beta)
    return out
