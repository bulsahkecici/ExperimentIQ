"""Acceptance criteria of the simulation studies, with Monte Carlo uncertainty.

A simulated error rate is an estimate. A criterion is met only when its whole 99%
Clopper-Pearson interval is on the right side of the limit, and failed when the whole
interval is on the wrong side. Anything else is ``INSUFFICIENT_PRECISION``: more
repetitions are needed, and the result is not a pass.

The limits are nominal values plus a tolerance that is fixed here, before any run. For a
5% test the tolerance is one percentage point, the rule of Cochran (1952) for judging
approximate tests. Rates below the nominal value are conservative and acceptable.
"""

from __future__ import annotations

import math
from typing import Any, Literal

from scipy.stats import beta

CONFIDENCE = 0.99

# Limits for rates. "max" rates must stay below the limit, "min" rates above it.
LIMITS: dict[str, tuple[Literal["max", "min"], float]] = {
    "type_i": ("max", 0.06),  # nominal 0.05, two-sided
    "fwer": ("max", 0.06),  # nominal 0.05
    "coverage": ("min", 0.94),  # nominal 0.95
    "false_ship": ("max", 0.03),  # nominal 0.025: one side of a two-sided 5% test
    "false_ship_guardrail": ("max", 0.06),  # nominal 0.05: one-sided non-inferiority test
    "false_harm": ("max", 0.06),  # nominal 0.05 for one guardrail exactly at its margin
    "ship_without_evidence": ("max", 0.01),  # nominal 0: the rule must fail closed
}
POWER_TOLERANCE = 0.02  # absolute difference from the design value
CUPED_TOLERANCE = 0.02  # absolute difference from rho squared


def clopper_pearson(count: int, n: int, confidence: float = CONFIDENCE) -> tuple[float, float]:
    tail = (1 - confidence) / 2
    low = 0.0 if count == 0 else float(beta.ppf(tail, count, n - count + 1))
    high = 1.0 if count == n else float(beta.isf(tail, count + 1, n - count))
    return low, high


def rate(count: int, n: int) -> dict[str, Any]:
    """A simulated rate with its Monte Carlo standard error and interval."""
    value = count / n
    low, high = clopper_pearson(count, n)
    return {
        "count": count,
        "n": n,
        "rate": value,
        "mc_se": math.sqrt(value * (1 - value) / n),
        "mc_low": low,
        "mc_high": high,
    }


def _status(low: float, high: float, lower: float, upper: float) -> str:
    if lower <= low and high <= upper:
        return "PASS"
    if high < lower or low > upper:
        return "FAIL"
    return "INSUFFICIENT_PRECISION"


def check_rate(name: str, count: int, n: int) -> dict[str, Any]:
    """Compare a simulated rate with the limit ``name``."""
    side, limit = LIMITS[name]
    result = rate(count, n)
    bounds = (0.0, limit) if side == "max" else (limit, 1.0)
    return {
        **result,
        "criterion": name,
        "side": side,
        "limit": limit,
        "status": _status(result["mc_low"], result["mc_high"], *bounds),
    }


def check_power(count: int, n: int, expected: float) -> dict[str, Any]:
    """Compare simulated power with the design calculation."""
    result = rate(count, n)
    low, high = expected - POWER_TOLERANCE, expected + POWER_TOLERANCE
    return {
        **result,
        "criterion": "power",
        "side": "both",
        "limit": [low, high],
        "expected": expected,
        "status": _status(result["mc_low"], result["mc_high"], low, high),
    }


def check_mean(mean: float, se: float, expected: float, tolerance: float) -> dict[str, Any]:
    """Compare a simulated mean with its theoretical value."""
    half = 2.5758293035489004 * se
    low, high = expected - tolerance, expected + tolerance
    return {
        "mean": mean,
        "mc_se": se,
        "criterion": "mean",
        "limit": [low, high],
        "expected": expected,
        "status": _status(mean - half, mean + half, low, high),
    }


def overall_status(checks: dict[str, dict[str, Any]]) -> str:
    statuses = {check["status"] for check in checks.values()}
    for status in ("FAIL", "INSUFFICIENT_PRECISION"):
        if status in statuses:
            return status
    return "PASS"
