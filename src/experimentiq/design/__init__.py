"""Experiment design: sample size, power, duration, and pre-registration."""

from experimentiq.design.duration import estimate_duration
from experimentiq.design.power import power_binary, power_continuous
from experimentiq.design.preregistration import PreRegistration, create_preregistration
from experimentiq.design.sample_size import (
    sample_size_binary,
    sample_size_continuous,
    sample_size_ratio,
)

__all__ = [
    "PreRegistration",
    "create_preregistration",
    "estimate_duration",
    "power_binary",
    "power_continuous",
    "sample_size_binary",
    "sample_size_continuous",
    "sample_size_ratio",
]
