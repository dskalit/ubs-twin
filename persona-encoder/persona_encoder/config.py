"""Every tunable number in one place, with the reason it has its value."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]  # persona-encoder/
DATA_DIR = PROJECT_DIR.parent / "Data"
OUTPUT_DIR = PROJECT_DIR / "outputs"
# Starter kit + pragmatiq people in the same format (built by ../unified-data/build_dataset.py).
COMBINED_DATA_DIR = PROJECT_DIR.parent / "unified-data" / "output"
COMBINED_OUTPUT_DIR = OUTPUT_DIR / "combined"
PRIMARY_SOURCE = "starter_kit"  # the source Alexia and the twin's users come from

SEED = 7
DEMO_PROFILE_ID = "P00001"  # Alexia. Always placed in the test split.

# Tokenizer -----------------------------------------------------------------------
# The plan proposed <10, 10-50, 50-200, 200-1000, 1000+. In this ledger every salary,
# every bonus and nearly every rent falls in "1000+", which hides income level, the
# largest difference between people. These edges keep the plan's four and add
# intermediate ones, about six per decade.
AMOUNT_EDGES_CHF = (10, 15, 20, 30, 50, 70, 100, 150, 200, 300, 500, 700,
                    1_000, 1_500, 2_000, 3_000, 5_000, 7_000, 10_000, 15_000)
# Recency bucket = floor(log2(1 + days before the as-of date)); 2**10 days covers the
# two-year ledger.
RECENCY_MAX_BUCKET = 10
# Relative amount, added after the first run (outputs/v1_plan_tokenizer): each event's CHF
# divided by the median of its category in the same window. The amount bins are 1.4-1.7x
# wide, so a salary moving ±4 % and one moving ±21 % mostly share a bin; these edges
# (ratios to the median) tell them apart.
RELATIVE_EDGES = (0.70, 0.85, 0.93, 0.97, 1.03, 1.07, 1.15, 1.30)

# Evaluation protocol ---------------------------------------------------------------
CUT_MONTH = "2025-12"        # encoder and probe inputs end here; labels come after it
HISTORY_MONTHS = (3, 6, 12)  # how much of a person's history the twin has seen
LABEL_MONTHS = 12            # labels are measured on the 12 months after the cut
# Month-to-month variation (coefficient of variation) of regular income in this ledger:
# 3-6 % for employed and part-time profiles, 6-10 % for retired, student and unemployed
# profiles, 15-26 % for self-employed ones. 12 % sits in the gap.
IRREGULAR_INCOME_CV = 0.12
SPLIT_FRACTIONS = (0.6, 0.2, 0.2)  # train / validation / test, by profile
BOOTSTRAP_ROUNDS = 2000

# Interpretable layer (the plan's fallback) -----------------------------------------
RECENCY_HALF_LIFE_MONTHS = 6.0
CONFIDENCE_TOLERANCE = 0.10  # confidence = P(true long-run value within ±10 % of the shown one)
CATEGORY_GROUPS = {
    "income": ("salary_or_support",),
    "fixed_costs": ("housing_rent", "health_insurance", "telecom", "transport", "utilities"),
    "variable_spending": ("groceries", "restaurants", "leisure", "retail", "pharmacy"),
}
ONE_OFF_CATEGORIES = ("annual_bonus", "education", "travel", "unexpected_expense")


@dataclass(frozen=True)
class ModelConfig:
    d_model: int = 64      # plan: 64-128 hidden dimensions
    n_heads: int = 4
    n_layers: int = 2      # plan: 2-4 layers
    d_ff: int = 256
    dropout: float = 0.1
    max_events: int = 320  # a 12-month window holds about 230 events; longer ones keep the latest
    relative_amount: bool = True  # False reproduces the plan-literal tokenizer (v1)


@dataclass(frozen=True)
class TrainConfig:
    epochs: int = 40
    batch_size: int = 64
    lr: float = 1e-3
    weight_decay: float = 0.01
    warmup_steps: int = 100
    windows_per_profile: int = 4  # random history windows drawn per training profile per epoch
    min_window_months: int = 3
    max_window_months: int = 12
    mask_rate: float = 0.15
    mask_category_prob: float = 0.5  # a masked event always hides its amount; half also hide the category
    patience: int = 6
    grad_clip: float = 1.0
