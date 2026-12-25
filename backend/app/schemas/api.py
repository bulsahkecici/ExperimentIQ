"""Pydantic request and response models."""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

MetricType = Literal["binary", "continuous", "revenue", "count", "ratio"]
Alternative = Literal["two-sided", "greater", "less"]
ReportFormat = Literal["json", "markdown", "html", "csv", "pdf"]

MAX_INLINE_VALUES = 200_000


class GuardrailSpec(BaseModel):
    """Pre-registered non-inferiority guardrail on a unit-level metric."""

    model_config = ConfigDict(extra="forbid")

    metric: str = Field(min_length=1)
    margin: float = Field(ge=0)
    higher_is_better: bool = True
    # Per-user aggregation of event rows; see experimentiq.decision.guardrails.
    aggregation: Literal["mean", "sum", "max"] | None = None


class ExperimentCreate(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    hypothesis: str = ""
    primary_metric: str = "converted"
    metric_type: MetricType = "binary"
    randomization_unit: str = "user_id"
    planned_sample_size: int = Field(default=0, ge=0)
    alpha: float = Field(default=0.05, gt=0, lt=1)
    power: float = Field(default=0.8, gt=0, lt=1)
    mde: float = 0.02
    # The required improvement, also for a lower-is-better metric; never negative.
    minimum_practical_effect: float | None = Field(default=None, ge=0)
    higher_is_better: bool = True
    control_label: str = "control"
    treatment_label: str = "treatment"
    # A/B/n: list every treatment arm (each is compared with control, with a
    # Holm correction). If omitted, every non-control arm of the allocation is used.
    treatment_labels: list[str] | None = Field(default=None, min_length=1, max_length=10)
    expected_allocation: dict[str, float] | None = None
    guardrails: list[GuardrailSpec] = Field(default_factory=list)
    config: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check_design(self) -> "ExperimentCreate":
        arms = self.arms()
        if self.control_label in arms or len(set(arms)) != len(arms):
            raise ValueError("treatment labels must be unique and different from the control label")
        if self.expected_allocation is not None:
            values = list(self.expected_allocation.values())
            if len(values) < 2 or any(v < 0 for v in values) or sum(values) <= 0:
                raise ValueError("expected_allocation needs at least two non-negative shares")
            if not {self.control_label, *arms} <= set(self.expected_allocation):
                raise ValueError(
                    "expected_allocation must include the control and every treatment label"
                )
        alternative = self.config.get("alternative") or "two-sided"
        improvement = "greater" if self.higher_is_better else "less"
        if alternative not in {"two-sided", improvement}:
            raise ValueError(
                f"alternative '{alternative}' contradicts higher_is_better={self.higher_is_better}; "
                f"use 'two-sided' or '{improvement}'"
            )
        return self

    def arms(self) -> list[str]:
        if self.treatment_labels:
            return list(self.treatment_labels)
        if self.expected_allocation and len(self.expected_allocation) > 2:
            return [k for k in self.expected_allocation if k != self.control_label]
        return [self.treatment_label]


class SampleSizeRequest(BaseModel):
    metric_type: MetricType = "binary"
    baseline_rate: float | None = None
    baseline_mean: float | None = None
    std: float | None = None
    mde_absolute: float | None = None
    mde_relative: float | None = None
    alpha: float = Field(default=0.05, gt=0, lt=1)
    power: float = Field(default=0.8, gt=0, lt=1)
    alternative: Alternative = "two-sided"
    # The MDE is the size of the improvement; for a lower-is-better metric it is
    # a reduction (the treatment value is baseline minus MDE).
    higher_is_better: bool = True
    allocation: float = Field(default=0.5, gt=0, lt=1)
    n_variants: int = Field(default=2, ge=2, le=20)
    daily_traffic: float | None = Field(default=None, gt=0)


class PowerRequest(BaseModel):
    baseline_rate: float = Field(gt=0, lt=1)
    treatment_rate: float = Field(gt=0, lt=1)
    n_control: int = Field(ge=1)
    n_treatment: int = Field(ge=1)
    alpha: float = Field(default=0.05, gt=0, lt=1)
    alternative: Alternative = "two-sided"


class FrequentistRequest(BaseModel):
    metric_type: MetricType = "binary"
    control: list[float] = Field(min_length=1, max_length=MAX_INLINE_VALUES)
    treatment: list[float] = Field(min_length=1, max_length=MAX_INLINE_VALUES)
    alternative: Alternative = "two-sided"
    method: Literal["welch", "mann_whitney"] | None = None


class BayesianRequest(BaseModel):
    conversions_control: int = Field(ge=0)
    n_control: int = Field(ge=1)
    conversions_treatment: int = Field(ge=0)
    n_treatment: int = Field(ge=1)
    prior_alpha: float = Field(default=1.0, gt=0)
    prior_beta: float = Field(default=1.0, gt=0)
    rope: float = 0.0
    practical_effect: float = 0.0


class CupedRequest(BaseModel):
    records: list[dict[str, Any]] = Field(min_length=4, max_length=MAX_INLINE_VALUES)
    outcome: str = "revenue"
    covariate: str = "pre_experiment_revenue"


class SequentialLook(BaseModel):
    model_config = ConfigDict(extra="forbid")

    n_control: int = Field(ge=1)
    n_treatment: int = Field(ge=1)
    conversions_control: int = Field(ge=0)
    conversions_treatment: int = Field(ge=0)


class SequentialRequest(BaseModel):
    looks: list[SequentialLook] = Field(min_length=1, max_length=50)
    planned_n_total: int = Field(ge=2)
    alpha: float = Field(default=0.05, gt=0, lt=1)
    futility_z: float | None = 0.0
    higher_is_better: bool = True


class CausalRequest(BaseModel):
    records: list[dict[str, Any]] = Field(min_length=20, max_length=MAX_INLINE_VALUES)
    outcome: str = "converted"
    treatment_col: str = "treatment"
    features: list[str] = Field(min_length=1)
    method: Literal["s_learner", "t_learner", "x_learner", "r_learner"] = "t_learner"
    # Assignment probability of the design; estimated from the data when omitted.
    propensity: float | None = Field(default=None, gt=0, lt=1)
    # Measurement time column of each feature, compared with the assignment time column.
    measured_at: dict[str, str] | None = None
    assigned_at: str | None = None


class DecisionPolicyModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    alpha: float = Field(default=0.05, gt=0, lt=1)
    minimum_practical_effect: float | None = None
    require_ci_above_mpe: bool = True
    max_expected_loss: float | None = None
    require_guardrails: bool = True
    require_planned_sample: bool = True


class DecisionRequest(BaseModel):
    quality: dict[str, Any]
    frequentist: dict[str, Any]
    bayesian: dict[str, Any] | None = None
    guardrails: list[dict[str, Any]] = Field(default_factory=list)
    planned_sample_size: int | None = None
    observed_sample_size: int = Field(ge=0)
    policy: DecisionPolicyModel = Field(default_factory=DecisionPolicyModel)
    sequential: dict[str, Any] | None = None
    preregistered: bool = False
    higher_is_better: bool = True
    planned_guardrails: list[GuardrailSpec] | None = None
    bayesian_supported: bool = True


class SimulationRequest(BaseModel):
    mode: Literal["quick", "full"] = "quick"
    seed: int = 42


class MappingRequest(BaseModel):
    mapping: dict[str, str]
