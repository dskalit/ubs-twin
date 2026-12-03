"""Fixed wording of the result (plan 04 §4, §7): labels of uncertainty groups, shocks and drivers, and
descriptions of value-of-information items. No free text generation: every sentence is a template filled
with numbers produced by the engine.

The formula templates of trace segments live in ``fintwin.engine.trace.FORMULAS`` (the engine builds the
segments); they are re-exported here so that ``explain`` is the one place to look up wording.
"""

from __future__ import annotations

from fintwin.engine.trace import FORMULAS  # noqa: F401  (re-export)

DISCLAIMER = "Simulations under stated assumptions, not forecasts or financial advice."

#: plan 04 §4: plain-language label per uncertainty group
GROUP_LABELS = {
    "habits": "what we don't know yet about your spending and income habits",
    "salary": "how well-paid your future job will be",
    "macro": "inflation, wages and markets",
    "shocks": "unexpected events and month-to-month ups and downs",
}
GROUP_ORDER = ("habits", "salary", "macro", "shocks")

SHOCK_LABELS = {"job_loss": "Job loss", "high_unexpected_expenses": "Many unexpected expenses"}

#: per-path tally -> (label, unit); ``salary_z:<slot>`` is handled by :func:`driver_label`. Only inputs of the
#: simulation are drivers; outcomes such as months with negative cash or the funding gap are left out (plan 04 §3).
DRIVER_LABELS = {
    "months_unemployed": ("months without a job", "months"),
    "job_loss_occurred": ("a job loss happening (share of futures)", "share"),
    "unexpected_total_chf": ("unexpected expenses", "CHF"),
    "avg_inflation": ("average yearly inflation", "fraction/year"),
    "avg_investment_return": ("average yearly investment return", "fraction/year"),
}
DRIVER_ORDER = tuple(DRIVER_LABELS)
OUTCOME_TALLIES = ("months_cash_negative", "months_at_credit_limit", "unfunded_total_chf")


def driver_label(tally: str) -> tuple[str, str]:
    """``(label, unit)`` of a per-path tally, in plain language (never an internal slot name)."""
    if tally in DRIVER_LABELS:
        return DRIVER_LABELS[tally]
    if tally.startswith("salary_z:job") and tally.removeprefix("salary_z:job").isdigit():
        k = int(tally.removeprefix("salary_z:job"))
        ordinal = JOB_ORDINALS[k - 1] if 0 < k <= len(JOB_ORDINALS) else f"no. {k}"
        return f"how well-paid your {ordinal} job turns out (above 0 = better than typical)", "standard deviations"
    return tally.replace("_", " "), ""


VOI_HISTORY_ID = "more_history_6m"
VOI_HISTORY_LABEL = "Six more months of transactions"
VOI_HISTORY_DESCRIPTION = ("With 6 more months of data the twin would know your habits better (confidence "
                           "{now} % to {later} %); the spread of net worth in {month} would shrink by about "
                           "CHF {sd}.")
VOI_HISTORY_DESCRIPTION_NOISE = ("With 6 more months of data the twin would know your habits better (confidence "
                                 "{now} % to {later} %), but the spread of net worth in {month} would show no "
                                 "measurable change.")
VOI_SALARY_ID = "known_salary:{event_id}"
VOI_SALARY_LABEL = "Knowing the salary of '{label}'"
VOI_SALARY_DESCRIPTION = ("If the gross annual salary of '{label}' were known in advance, the spread of net "
                          "worth in {month} would shrink by about CHF {sd}. Low end (25th percentile): CHF "
                          "{low}; high end (75th percentile): CHF {high} (gross per year, CHF of {basis}).")
VOI_SALARY_DESCRIPTION_NOISE = ("If the gross annual salary of '{label}' were known in advance, the spread of "
                                "net worth in {month} would show no measurable change. Low end (25th "
                                "percentile): CHF {low}; high end (75th percentile): CHF {high} (gross per "
                                "year, CHF of {basis}).")
JOB_ORDINALS = ("first", "second", "third", "fourth", "fifth", "sixth")
