"""Pre-registration records created before an experiment starts."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any

from experimentiq.exceptions import ValidationError


@dataclass(slots=True)
class PreRegistration:
    hypothesis: str
    primary_metric: str
    mde: float
    significance_level: float
    statistical_power: float
    planned_sample_size: int
    randomization_unit: str
    planned_duration_days: int
    stopping_rule: str
    inclusion_criteria: str
    exclusion_criteria: str
    guardrail_thresholds: dict[str, float]
    decision_criteria: dict[str, Any]
    secondary_metrics: list[str] = field(default_factory=list)
    guardrail_metrics: list[str] = field(default_factory=list)
    alternative: str = "two-sided"
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    config_hash: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _hash_payload(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _content_hash(record: dict[str, Any]) -> str:
    return _hash_payload(
        {k: v for k, v in record.items() if k not in {"config_hash", "created_at"}}
    )


def is_intact(record: dict[str, Any], config_hash: str) -> bool:
    """Whether a stored record still has the content that was hashed at registration."""
    return _content_hash(record) == config_hash == record.get("config_hash")


def create_preregistration(**kwargs: Any) -> PreRegistration:
    required = [
        "hypothesis",
        "primary_metric",
        "mde",
        "significance_level",
        "statistical_power",
        "planned_sample_size",
        "randomization_unit",
        "planned_duration_days",
        "stopping_rule",
        "inclusion_criteria",
        "exclusion_criteria",
        "guardrail_thresholds",
        "decision_criteria",
    ]
    missing = [name for name in required if name not in kwargs or kwargs[name] in (None, "")]
    if missing:
        raise ValidationError(f"Missing pre-registration fields: {missing}")
    record = PreRegistration(**kwargs)
    record.config_hash = _content_hash(record.to_dict())
    return record
