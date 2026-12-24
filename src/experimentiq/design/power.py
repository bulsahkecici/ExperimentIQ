"""Analytic power calculations."""

from __future__ import annotations

from typing import Any

import numpy as np
from scipy.stats import norm

from experimentiq.design.sample_size import _z
from experimentiq.exceptions import ValidationError
from experimentiq.types import HypothesisSide


def power_binary(
    baseline_rate: float,
    treatment_rate: float,
    n_control: int,
    n_treatment: int,
    alpha: float = 0.05,
    alternative: str | HypothesisSide = HypothesisSide.TWO_SIDED,
) -> dict[str, Any]:
    alternative = HypothesisSide(alternative)
    if n_control < 1 or n_treatment < 1:
        raise ValidationError("sample sizes must be positive")
    z_a, _ = _z(alpha, 0.8, alternative)
    delta = treatment_rate - baseline_rate
    se = np.sqrt(
        baseline_rate * (1 - baseline_rate) / n_control
        + treatment_rate * (1 - treatment_rate) / n_treatment
    )
    if se == 0:
        power = 1.0 if delta != 0 else float(alpha)
    elif alternative == HypothesisSide.TWO_SIDED:
        z = abs(delta) / se
        power = float(norm.cdf(z - z_a) + norm.cdf(-z - z_a))
    elif alternative == HypothesisSide.GREATER:
        power = float(norm.cdf(delta / se - z_a))
    else:
        power = float(norm.cdf(-delta / se - z_a))
    return {
        "power": power,
        "delta": delta,
        "se": float(se),
        "n_control": n_control,
        "n_treatment": n_treatment,
        "alpha": alpha,
        "alternative": alternative.value,
    }


def power_continuous(
    mean_diff: float,
    std: float,
    n_control: int,
    n_treatment: int,
    alpha: float = 0.05,
    alternative: str | HypothesisSide = HypothesisSide.TWO_SIDED,
    std_treatment: float | None = None,
) -> dict[str, Any]:
    alternative = HypothesisSide(alternative)
    if n_control < 1 or n_treatment < 1:
        raise ValidationError("sample sizes must be positive")
    sd_t = std if std_treatment is None else std_treatment
    z_a, _ = _z(alpha, 0.8, alternative)
    se = np.sqrt(std**2 / n_control + sd_t**2 / n_treatment)
    if se == 0:
        power = 1.0 if mean_diff != 0 else float(alpha)
    elif alternative == HypothesisSide.TWO_SIDED:
        z = abs(mean_diff) / se
        power = float(norm.cdf(z - z_a) + norm.cdf(-z - z_a))
    elif alternative == HypothesisSide.GREATER:
        power = float(norm.cdf(mean_diff / se - z_a))
    else:
        power = float(norm.cdf(-mean_diff / se - z_a))
    return {
        "power": power,
        "delta": mean_diff,
        "se": float(se),
        "n_control": n_control,
        "n_treatment": n_treatment,
        "alpha": alpha,
        "alternative": alternative.value,
    }


def power_curve_binary(
    baseline_rate: float,
    n_control: int,
    n_treatment: int,
    mde_grid: list[float] | None = None,
    alpha: float = 0.05,
    alternative: str | HypothesisSide = HypothesisSide.TWO_SIDED,
) -> list[dict[str, float]]:
    if mde_grid is None:
        mde_grid = [x / 1000 for x in range(0, 51)]
    rows = []
    for mde in mde_grid:
        treatment = min(max(baseline_rate + mde, 1e-6), 1 - 1e-6)
        result = power_binary(
            baseline_rate, treatment, n_control, n_treatment, alpha=alpha, alternative=alternative
        )
        rows.append({"mde_absolute": mde, "power": result["power"]})
    return rows


def power_curve_continuous(
    std: float,
    n_control: int,
    n_treatment: int,
    mde_grid: list[float],
    alpha: float = 0.05,
    alternative: str | HypothesisSide = HypothesisSide.TWO_SIDED,
) -> list[dict[str, float]]:
    return [
        {
            "mde_absolute": mde,
            "power": power_continuous(
                mde, std, n_control, n_treatment, alpha=alpha, alternative=alternative
            )["power"],
        }
        for mde in mde_grid
    ]
