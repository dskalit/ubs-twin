"""Value of information (plan 04 §5, user-facing feature 4): only actionable information is listed.

1. ``known_salary:<event_id>`` for the first ``start_job`` event of the branch without a known salary:
   ``sd_reduction_chf`` from the run with that job's salary draw frozen at ``z = 0`` (the ``salary``-frozen run
   of the breakdown when the branch has one job) and, per in-horizon goal, the probability at the 25th
   (``z = -0.674``) and 75th (``z = +0.674``) salary percentile. Goals whose low and high probabilities are
   equal are left out (the salary does not matter for them).
2. ``more_history_6m``: the run with the profile's projected posteriors after 6 more months (plan 01 §8.4).

``sd_reduction_chf`` is ``sd(full) - sd(re-run)`` under the noise rule (``analysis/noise.py``): 0 when it is
below 2 bootstrap standard errors, and the description then says "no measurable change". Re-runs use
``analysis_n_paths``.
"""

from __future__ import annotations

import math
from typing import Any

from fintwin.analysis.goals import GoalResult, goal_results
from fintwin.analysis.noise import SdReduction
from fintwin.analysis.runs import AnalysisRuns
from fintwin.engine.items import Item
from fintwin.engine.run import BranchOutcome
from fintwin.explain import templates, text
from fintwin.explain.trace import r2
from fintwin.profile.models import Profile

#: 25th / 75th percentile of the standard normal (plan 04 §5)
Z_QUARTILE = 0.674


def first_unknown_salary(outcome: BranchOutcome) -> Item | None:
    """The salary item of the first ``start_job`` event (job slot order) with an unknown salary."""
    items = [i for i in outcome.timeline.items.values() if i.kind == "salary" and i.salary is not None]
    items.sort(key=lambda i: int(i.salary.slot.removeprefix("job")))
    return next((i for i in items if not i.salary.known), None)


def gross_salary_at_start(item: Item, z: float) -> float:
    """Gross annual salary (CHF per year) of the job in its start month for the salary draw ``z``:
    ``exp(mu_ln + sigma_ln z) x workload``. In CHF of the request's ``start_month``, i.e. deflated by the wage
    index (the simulation's nominal gross is this value times ``W_t / W_0``)."""
    s = item.salary
    t = min(max(s.start_t, 0), len(s.mu_ln) - 1)
    return float(math.exp(s.mu_ln[t] + s.sigma_ln[t] * z) * s.workload[t])


def _probabilities(profile: Profile, run: Any) -> dict[str, GoalResult]:
    return {g.goal_id: g for g in goal_results(profile.goals, run)}


def salary_item(profile: Profile, outcome: BranchOutcome, runs: AnalysisRuns, end_month: str) -> dict | None:
    """The ``known_salary:<event_id>`` item of the branch, or ``None`` if every salary is known."""
    item = first_unknown_salary(outcome)
    if item is None:
        return None
    slot = item.salary.slot
    red: SdReduction = runs.sd_reduction(runs.run(outcome), runs.run(outcome, salary_z={slot: 0.0}))
    low = _probabilities(profile, runs.run(outcome, salary_z={slot: -Z_QUARTILE}))
    high = _probabilities(profile, runs.run(outcome, salary_z={slot: Z_QUARTILE}))
    low_chf, high_chf = gross_salary_at_start(item, -Z_QUARTILE), gross_salary_at_start(item, Z_QUARTILE)
    ranges = [{"goal_id": gid, "low_case_salary_chf": r2(low_chf),
               "low_case_probability": round(low[gid].probability, 4), "high_case_salary_chf": r2(high_chf),
               "high_case_probability": round(high[gid].probability, 4)}
              for gid in low if low[gid].probability is not None and high[gid].probability is not None
              and round(low[gid].probability, 4) != round(high[gid].probability, 4)]
    label = item.label.removeprefix("Salary: ")
    template = templates.VOI_SALARY_DESCRIPTION if red.measurable else templates.VOI_SALARY_DESCRIPTION_NOISE
    return {"id": templates.VOI_SALARY_ID.format(event_id=item.salary.event_id),
            "label": templates.VOI_SALARY_LABEL.format(label=label),
            "description": template.format(label=label, month=end_month, sd=text.amount(red.value),
                                           low=text.amount(low_chf), high=text.amount(high_chf),
                                           basis=outcome.run.months[0]),
            "metric": "net_worth_end", "sd_reduction_chf": r2(red.value), "goal_probability_ranges": ranges}


def history_item(profile: Profile, outcome: BranchOutcome, runs: AnalysisRuns, end_month: str) -> dict:
    """The ``more_history_6m`` item: spread with the posteriors expected after 6 more months."""
    red = runs.sd_reduction(runs.run(outcome), runs.run(outcome, projected=True))
    conf = profile.confidence
    template = (templates.VOI_HISTORY_DESCRIPTION if red.measurable
                else templates.VOI_HISTORY_DESCRIPTION_NOISE)
    return {"id": templates.VOI_HISTORY_ID, "label": templates.VOI_HISTORY_LABEL,
            "description": template.format(now=text.pct(conf.overall),
                                           later=text.pct(conf.projected_overall_after_6_more_months),
                                           month=end_month, sd=text.amount(red.value)),
            "metric": "net_worth_end", "sd_reduction_chf": r2(red.value), "goal_probability_ranges": []}


def value_of_information(profile: Profile, outcome: BranchOutcome, runs: AnalysisRuns) -> list[dict]:
    """VOI items of one branch: the salary item (if any), then ``more_history_6m``."""
    end_month = outcome.run.months[-1]
    items = []
    sal = salary_item(profile, outcome, runs, end_month)
    if sal is not None:
        items.append(sal)
    items.append(history_item(profile, outcome, runs, end_month))
    return items
