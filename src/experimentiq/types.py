"""Shared typed structures used across the engine."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


def as_bool(value: Any, default: bool = True) -> bool:
    """Read a flag that may arrive as text; ``"false"`` is not true."""
    if value is None or value == "":
        return default
    if isinstance(value, str):
        return value.strip().lower() not in {"false", "0", "no"}
    return bool(value)


class MetricType(str, Enum):
    BINARY = "binary"
    CONTINUOUS = "continuous"
    REVENUE = "revenue"
    RATIO = "ratio"
    COUNT = "count"


class HypothesisSide(str, Enum):
    TWO_SIDED = "two-sided"
    GREATER = "greater"
    LESS = "less"


class ExperimentStatus(str, Enum):
    DRAFT = "DRAFT"
    PREREGISTERED = "PREREGISTERED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    ARCHIVED = "ARCHIVED"
    INVALIDATED = "INVALIDATED"


class DecisionLabel(str, Enum):
    SHIP = "SHIP"
    DO_NOT_SHIP = "DO_NOT_SHIP"
    CONTINUE_EXPERIMENT = "CONTINUE_EXPERIMENT"
    STOP_FOR_HARM = "STOP_FOR_HARM"
    INCONCLUSIVE = "INCONCLUSIVE"
    INVALID_EXPERIMENT = "INVALID_EXPERIMENT"


class Severity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


@dataclass(slots=True)
class Interval:
    low: float
    high: float
    level: float = 0.95
    method: str = "unspecified"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class TestResult:
    method: str
    estimand: str
    estimate: float
    statistic: float | None
    p_value: float | None
    ci: Interval | None
    n_control: int
    n_treatment: int
    alternative: str
    assumptions: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    extras: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        return payload


@dataclass(slots=True)
class QualityFinding:
    check: str
    severity: Severity
    message: str
    details: dict[str, Any] = field(default_factory=dict)
    blocks_decision: bool = False

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["severity"] = self.severity.value
        return payload
