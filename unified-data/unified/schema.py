"""The common format both sources are converted to.

Only columns the twin and the persona encoder use are kept. Columns that were constant
(country, currency, `synthetic`), cosmetic (display_name, description, account_id) or that
would leak the answer (the starter kit's reference_monthly_net_income_chf and
reference_monthly_rent_chf, which are the generator's own targets) are left out.

Every table has a provenance column: `imputed` on rows, `imputed_columns` on profiles.
"""
from __future__ import annotations

WINDOW_START = "2025-01-01"  # first ledger day; also the as-of date of the opening snapshot
WINDOW_END = "2026-12-31"    # last ledger day (24 months)
N_MONTHS = 24

SOURCE_STARTER_KIT = "starter_kit"
SOURCE_PRAGMATIQ = "pragmatiq"
SOURCES = (SOURCE_STARTER_KIT, SOURCE_PRAGMATIQ)

# Same category names as Data/synthetic-transactions.csv, grouped as the persona encoder
# groups them (persona-encoder/persona_encoder/config.py).
CATEGORY_GROUPS = {
    "income": ("salary_or_support",),
    "fixed_costs": ("housing_rent", "health_insurance", "telecom", "transport", "utilities"),
    "variable_spending": ("groceries", "restaurants", "leisure", "retail", "pharmacy"),
    "one_off": ("annual_bonus", "education", "travel", "unexpected_expense"),
}
CATEGORIES = tuple(c for group in CATEGORY_GROUPS.values() for c in group)
INCOME_CATEGORIES = ("salary_or_support", "annual_bonus")  # positive amounts; everything else negative

CANTONS = ("BE", "BS", "FR", "GE", "LU", "NE", "SG", "TI", "VD", "ZH")
EMPLOYMENT_STATUSES = ("employed", "part_time", "retired", "self_employed", "student", "unemployed")
HOUSEHOLD_TYPES = ("couple", "family", "shared_housing", "single")
GOAL_NAMES = ("Career transition", "Education flexibility", "Emergency savings", "Housing deposit",
              "Long-term financial resilience", "Retirement reserve")
PRIORITIES = ("high", "medium")
ASSET_TYPES = ("cash", "investment_portfolio")
LIABILITY_TYPES = ("personal_loan",)

# Output files keep the starter kit's names so code written against Data/ can point here.
# dtype is one of: str, int, float, bool, date.
TABLES: dict[str, dict] = {
    "profiles": {
        "file": "synthetic-profiles.csv",
        "key": "profile_id",
        "columns": {
            "profile_id": "str",
            "source_dataset": "str",
            "age_at_start": "int",
            "canton": "str",
            "employment_status": "str",
            "household_type": "str",
            "opening_cash_chf": "float",
            "as_of_date": "date",
            "imputed_columns": "str",    # ';'-separated column names; empty when nothing was imputed
            "imputation_donor": "str",   # starter-kit profile the imputed values were copied from
        },
        "optional": ("imputed_columns", "imputation_donor"),
    },
    "transactions": {
        "file": "synthetic-transactions.csv",
        "key": "transaction_id",
        "columns": {
            "transaction_id": "str",
            "profile_id": "str",
            "date": "date",
            "category": "str",
            "amount_chf": "float",       # signed: income positive, spending negative
            "imputed": "bool",
        },
    },
    "goals": {
        "file": "synthetic-goals.csv",
        "key": "goal_id",
        "columns": {
            "goal_id": "str",
            "profile_id": "str",
            "goal_name": "str",
            "target_amount_chf": "float",
            "target_date": "date",
            "priority": "str",
            "imputed": "bool",
        },
    },
    "assets": {
        "file": "synthetic-assets.csv",
        "key": "asset_id",
        "columns": {
            "asset_id": "str",
            "profile_id": "str",
            "asset_type": "str",
            "value_chf": "float",        # on as_of_date; the cash asset equals opening_cash_chf
            "imputed": "bool",
        },
    },
    "liabilities": {
        "file": "synthetic-liabilities.csv",
        "key": "liability_id",
        "columns": {
            "liability_id": "str",
            "profile_id": "str",
            "liability_type": "str",
            "opening_principal_chf": "float",
            "annual_interest_rate": "float",
            "imputed": "bool",
        },
    },
}

ALLOWED_VALUES = {
    ("profiles", "source_dataset"): SOURCES,
    ("profiles", "canton"): CANTONS,
    ("profiles", "employment_status"): EMPLOYMENT_STATUSES,
    ("profiles", "household_type"): HOUSEHOLD_TYPES,
    ("transactions", "category"): CATEGORIES,
    ("goals", "goal_name"): GOAL_NAMES,
    ("goals", "priority"): PRIORITIES,
    ("assets", "asset_type"): ASSET_TYPES,
    ("liabilities", "liability_type"): LIABILITY_TYPES,
}


def columns(table: str) -> list[str]:
    return list(TABLES[table]["columns"])
