"""Pydantic models mirroring ``contracts/profile.schema.json`` (plan 01 §9).

The models are strict (``extra="forbid"``) and carry the same constraints as the JSON schema, so a
``Profile`` that was constructed is also schema-valid. ``Profile.to_json_dict()`` serialises with the
rounding of plan 00 §4 (money to 2 decimals, only when serialising).
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

SCHEMA_VERSION = "1.0.0"

Month = Annotated[str, StringConstraints(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")]
Canton = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]
Fraction = Annotated[float, Field(ge=0, le=1)]
Interval = Annotated[list[float], Field(min_length=2, max_length=2)]
HousingRooms = Literal["room_in_shared_flat", "1", "2", "3", "4", "5_plus"]
EmploymentStatus = Literal["student", "apprentice", "employed", "part_time", "self_employed", "unemployed",
                           "retired"]
EducationLevel = Literal["none", "compulsory", "vocational", "matura", "bachelor_uas", "bachelor_uni",
                         "master_uas", "master_uni", "phd", "unknown"]
Quality = Literal["official", "official_derived", "estimate", "placeholder"]
FallbackLevel = Literal["exact", "city", "canton", "region", "country", "wildcard"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class History(_Model):
    first_month: Month | None
    last_month: Month | None
    months_used: Annotated[int, Field(ge=0)]
    transactions_used: Annotated[int, Field(ge=0)]
    dropped_months: list[Month]


class Debt(_Model):
    debt_id: str
    type: Literal["personal_loan", "student_loan", "car_loan", "credit_card", "mortgage", "other"]
    principal_chf: Annotated[float, Field(ge=0)]
    annual_interest_rate: Annotated[float, Field(ge=0, le=1)]
    monthly_payment_chf: Annotated[float, Field(ge=0)]


class State(_Model):
    cash_chf: float
    investments_chf: Annotated[float, Field(ge=0)]
    debts: list[Debt]


class Household(_Model):
    adults: Annotated[int, Field(ge=1, le=6)]
    children: Annotated[int, Field(ge=0, le=10)]


class Employment(_Model):
    status: EmploymentStatus
    workload_pct: Annotated[float, Field(ge=0, le=100)]
    occupation_id: str | None


class Education(_Model):
    highest_completed: EducationLevel
    in_progress: EducationLevel | None
    field_id: str | None


class Context(_Model):
    age: Annotated[int, Field(ge=15, le=110)]
    canton: Canton
    city_id: str | None
    country: Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]
    household: Household
    housing_rooms: HousingRooms
    employment: Employment
    education: Education


class NIG(_Model):
    """Normal-Inverse-Gamma parameters (plan 01 §5)."""

    mu: float
    kappa: Annotated[float, Field(gt=0)]
    alpha: Annotated[float, Field(gt=0)]
    beta: Annotated[float, Field(gt=0)]


class StreamSummary(_Model):
    mean_chf: float
    ci90_chf: Interval
    noise_sd_chf: Annotated[float, Field(ge=0)]
    posterior: NIG


class OccurrencePosterior(_Model):
    a: Annotated[float, Field(gt=0)]
    b: Annotated[float, Field(gt=0)]


class EventSummary(_Model):
    probability: Fraction
    probability_ci90: Interval
    eligible_months: Annotated[list[Annotated[int, Field(ge=1, le=12)]], Field(min_length=1, max_length=12)]
    size_median_chf: Annotated[float, Field(ge=0)]
    size_mean_chf: Annotated[float, Field(ge=0)]
    occurrence_posterior: OccurrencePosterior
    size_posterior: NIG

    @field_validator("eligible_months")
    @classmethod
    def _unique(cls, value: list[int]) -> list[int]:
        if len(set(value)) != len(value):
            raise ValueError("eligible_months must be unique")
        return value


class FactorReference(_Model):
    table: str
    metric: str
    stat: str
    keys: dict[str, str]
    value_chf: float
    source_id: str
    fallback_level: FallbackLevel
    quality: Quality


class PersonalFactor(_Model):
    value: Annotated[float, Field(gt=0)]
    ci90: Interval
    reference: FactorReference


class Category(_Model):
    category: str
    label: str
    ledger_categories: list[str]
    class_: Literal["income", "habit_cost", "context_cost", "decision_cost", "shock"] = Field(alias="class")
    model: Literal["stream", "event"]
    direction: Literal["in", "out"]
    flexible: bool
    months_observed: Annotated[int, Field(ge=0)]
    prior_weight: Fraction
    stream: StreamSummary | None
    event: EventSummary | None
    personal_factor: PersonalFactor | None

    model_config = ConfigDict(extra="forbid", populate_by_name=True, protected_namespaces=())


class Goal(_Model):
    goal_id: str
    name: str
    type: Literal["emergency_fund", "education", "home_deposit", "travel", "car", "retirement", "other"]
    target_chf: Annotated[float, Field(gt=0)]
    target_month: Month
    priority: Literal["high", "medium", "low"]


class PlannedChange(_Model):
    category: str
    change_pct: Annotated[float, Field(ge=-100, le=200)]
    from_month: Month
    confidence: Literal["low", "medium", "high"]


class Preferences(_Model):
    lifestyle_choice: Literal["keep_same", "moderate", "follow_income"]
    lifestyle_multiplier: float
    spending_flexibility_pct: int
    emergency_buffer_chf: Annotated[float, Field(ge=0)]
    planned_changes: list[PlannedChange]
    monthly_saving_chf: Annotated[float, Field(ge=0)]
    risk_tolerance: Literal["low", "medium", "high"]
    income_ends_month: Month | None

    @field_validator("lifestyle_multiplier")
    @classmethod
    def _multiplier(cls, value: float) -> float:
        if value not in (0, 1, 1.5):
            raise ValueError("lifestyle_multiplier must be 0, 1 or 1.5")
        return value

    @field_validator("spending_flexibility_pct")
    @classmethod
    def _flexibility(cls, value: int) -> int:
        if value not in (0, 10, 20, 30):
            raise ValueError("spending_flexibility_pct must be 0, 10, 20 or 30")
        return value


class PeerGroup(_Model):
    key: str
    employment_status: str
    age_band: Literal["18-25", "26-35", "36-50", "51-65", "66+", "*"]
    size: Annotated[int, Field(ge=1)]
    fallback_level: Literal["cell", "status", "all"]


class Confidence(_Model):
    overall: Fraction
    by_category: dict[str, Fraction]
    net_flow_mean_chf: float
    net_flow_ci90_chf: Interval
    projected_overall_after_6_more_months: Fraction


class Warning_(_Model):
    code: Annotated[str, StringConstraints(pattern=r"^[A-Z_]+$")]
    message: str
    category: str | None = None


class Profile(_Model):
    schema_version: Literal["1.0.0"]
    profile_id: Annotated[str, StringConstraints(pattern=r"^(P[0-9]{5}|U-[0-9a-f]{8})$")]
    display_name: str | None
    source: Literal["dataset", "upload"]
    as_of_month: Month
    history: History
    state: State
    context: Context
    categories: Annotated[list[Category], Field(min_length=1)]
    goals: list[Goal]
    preferences: Preferences
    peer_group: PeerGroup
    confidence: Confidence
    warnings: list[Warning_]

    def to_json_dict(self, rounded: bool = True) -> dict[str, Any]:
        """JSON-ready dict (schema field names, ``category`` omitted from warnings when ``None``).

        ``rounded`` applies the serialisation rounding of plan 00 §4: amounts (keys ending in ``_chf``)
        to 2 decimals, factor intervals to 4, every other float (probabilities, posterior parameters)
        to 6 decimals.
        """
        doc = self.model_dump(mode="json", by_alias=True)
        for warning in doc["warnings"]:
            if warning.get("category") is None:
                warning.pop("category", None)
        return round_floats(doc) if rounded else doc


def round_floats(node: Any, key: str = "") -> Any:
    """Round floats of a JSON-like structure by the key they sit under (see ``Profile.to_json_dict``)."""
    if isinstance(node, bool):
        return node
    if isinstance(node, float):
        if key.endswith("_chf"):
            digits = 2
        elif key in ("value", "ci90"):
            digits = 4
        else:
            digits = 6
        rounded = round(node, digits)
        return 0.0 if rounded == 0 else rounded
    if isinstance(node, dict):
        return {k: round_floats(v, k) for k, v in node.items()}
    if isinstance(node, list):
        return [round_floats(v, key) for v in node]
    return node
