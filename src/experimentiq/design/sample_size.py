"""Analytic sample-size formulas for common experiment metrics.

Binary metrics use the unpooled two-proportion normal approximation.
Continuous metrics use the two-sample z/t normal approximation with a
shared variance unless group-specific variances are supplied.

References
----------
- Fleiss, Levin, Paik. Statistical Methods for Rates and Proportions.
- Chow, Shao, Wang. Sample Size Calculations in Clinical Research.
- Kohavi, Tang, Xu. Trustworthy Online Controlled Experiments, Cambridge, 2020.
"""

from __future__ import annotations

from math import ceil
from typing import Any

import numpy as np
from scipy.stats import norm

from experimentiq.exceptions import ValidationError
from experimentiq.types import HypothesisSide, MetricType


def _z(alpha: float, power: float, alternative: HypothesisSide) -> tuple[float, float]:
    if not 0 < alpha < 1:
        raise ValidationError("alpha must be in (0, 1)")
    if not 0 < power < 1:
        raise ValidationError("power must be in (0, 1)")
    tail = alpha / 2 if alternative == HypothesisSide.TWO_SIDED else alpha
    return float(norm.ppf(1 - tail)), float(norm.ppf(power))


def _allocation_weights(allocation: float) -> tuple[float, float]:
    if not 0 < allocation < 1:
        raise ValidationError("allocation is the treatment share and must be in (0, 1)")
    return 1.0 - allocation, allocation


def _per_comparison_alpha(alpha: float, n_variants: int) -> float:
    """Bonferroni split across the (n_variants - 1) treatment-vs-control tests."""
    return alpha / max(n_variants - 1, 1)


def absolute_from_relative(baseline: float, relative_effect: float) -> float:
    return baseline * relative_effect


def sample_size_binary(
    baseline_rate: float,
    mde_absolute: float | None = None,
    mde_relative: float | None = None,
    alpha: float = 0.05,
    power: float = 0.80,
    alternative: str | HypothesisSide = HypothesisSide.TWO_SIDED,
    allocation: float = 0.5,
    n_variants: int = 2,
) -> dict[str, Any]:
    """Sample size for a binary conversion metric.

    ``allocation`` is the planned treatment share for a two-arm design.
    For A/B/n, ``n_variants`` includes control; traffic is split equally
    unless a custom allocation is supplied for the first treatment. With
    more than one treatment the significance level is Bonferroni-split across
    the treatment-vs-control comparisons (``alpha_per_comparison``).
    """
    alternative = HypothesisSide(alternative)
    if not 0 < baseline_rate < 1:
        raise ValidationError("baseline_rate must be in (0, 1)")
    if mde_absolute is None and mde_relative is None:
        raise ValidationError("Provide mde_absolute or mde_relative")
    if mde_absolute is None:
        mde_absolute = absolute_from_relative(baseline_rate, float(mde_relative or 0.0))
    if float(mde_absolute) == 0:
        raise ValidationError("MDE must be non-zero")
    treatment_rate = baseline_rate + float(mde_absolute)
    if not 0 < treatment_rate < 1:
        raise ValidationError("baseline_rate + MDE must lie in (0, 1)")
    if n_variants < 2:
        raise ValidationError("n_variants must be at least 2")

    alpha_cmp = _per_comparison_alpha(alpha, n_variants)
    z_a, z_b = _z(alpha_cmp, power, alternative)
    p_c, p_t = baseline_rate, treatment_rate
    if n_variants == 2:
        w_c, w_t = _allocation_weights(allocation)
    else:
        w_c = w_t = 1.0 / n_variants

    # Unpooled variance with unequal allocation:
    # n_total = (z_a + z_b)^2 * (p_c(1-p_c)/w_c + p_t(1-p_t)/w_t) / delta^2
    variance_term = p_c * (1 - p_c) / w_c + p_t * (1 - p_t) / w_t
    n_total = ((z_a + z_b) ** 2) * variance_term / (mde_absolute**2)
    n_total_int = int(ceil(n_total))
    n_control = int(ceil(n_total_int * w_c))
    n_treatment = int(ceil(n_total_int * w_t))
    if n_variants > 2:
        per_arm = int(ceil(n_total_int / n_variants))
        n_control = per_arm
        n_treatment = per_arm
        n_total_int = per_arm * n_variants
    else:
        n_total_int = n_control + n_treatment  # the total is what the arms add up to

    return {
        "metric_type": MetricType.BINARY.value,
        "baseline_rate": baseline_rate,
        "treatment_rate": treatment_rate,
        "mde_absolute": float(mde_absolute),
        "mde_relative": float(mde_absolute) / baseline_rate,
        "alpha": alpha,
        "alpha_per_comparison": alpha_cmp,
        "multiplicity_correction": "bonferroni" if n_variants > 2 else "none",
        "power": power,
        "alternative": alternative.value,
        "allocation_treatment": allocation if n_variants == 2 else 1.0 / n_variants,
        "n_variants": n_variants,
        "n_control": n_control,
        "n_treatment": n_treatment,
        "n_total": n_total_int,
        "formula": "unpooled_two_proportion_normal",
        "assumptions": [
            "Independent randomization units",
            "Normal approximation to the difference in proportions",
            "Fixed horizon, no unplanned peeking",
            "MDE is the smallest effect worth detecting",
        ],
    }


def sample_size_continuous(
    baseline_mean: float,
    std: float,
    mde_absolute: float | None = None,
    mde_relative: float | None = None,
    alpha: float = 0.05,
    power: float = 0.80,
    alternative: str | HypothesisSide = HypothesisSide.TWO_SIDED,
    allocation: float = 0.5,
    n_variants: int = 2,
    std_treatment: float | None = None,
) -> dict[str, Any]:
    """Sample size for a continuous or revenue mean."""
    alternative = HypothesisSide(alternative)
    if std <= 0:
        raise ValidationError("std must be positive")
    if mde_absolute is None and mde_relative is None:
        raise ValidationError("Provide mde_absolute or mde_relative")
    if mde_absolute is None:
        if baseline_mean == 0:
            raise ValidationError("relative MDE is undefined when baseline_mean is 0")
        mde_absolute = abs(baseline_mean) * float(mde_relative or 0.0)
    mde_absolute = abs(float(mde_absolute))
    if mde_absolute == 0:
        raise ValidationError("MDE must be non-zero")

    if n_variants < 2:
        raise ValidationError("n_variants must be at least 2")
    alpha_cmp = _per_comparison_alpha(alpha, n_variants)
    z_a, z_b = _z(alpha_cmp, power, alternative)
    sd_t = std if std_treatment is None else std_treatment
    if sd_t <= 0:
        raise ValidationError("std_treatment must be positive")
    if n_variants == 2:
        w_c, w_t = _allocation_weights(allocation)
    else:
        w_c = w_t = 1.0 / n_variants

    variance_term = (std**2) / w_c + (sd_t**2) / w_t
    n_total = ((z_a + z_b) ** 2) * variance_term / (mde_absolute**2)
    n_total_int = int(ceil(n_total))
    n_control = int(ceil(n_total_int * w_c))
    n_treatment = int(ceil(n_total_int * w_t))
    if n_variants > 2:
        per_arm = int(ceil(n_total_int / n_variants))
        n_control = per_arm
        n_treatment = per_arm
        n_total_int = per_arm * n_variants
    else:
        n_total_int = n_control + n_treatment  # the total is what the arms add up to

    return {
        "metric_type": MetricType.CONTINUOUS.value,
        "baseline_mean": baseline_mean,
        "std": std,
        "std_treatment": sd_t,
        "mde_absolute": mde_absolute,
        "mde_relative": None if baseline_mean == 0 else mde_absolute / abs(baseline_mean),
        "alpha": alpha,
        "alpha_per_comparison": alpha_cmp,
        "multiplicity_correction": "bonferroni" if n_variants > 2 else "none",
        "power": power,
        "alternative": alternative.value,
        "allocation_treatment": allocation if n_variants == 2 else 1.0 / n_variants,
        "n_variants": n_variants,
        "n_control": n_control,
        "n_treatment": n_treatment,
        "n_total": n_total_int,
        "formula": "two_sample_mean_normal",
        "assumptions": [
            "Independent randomization units",
            "Finite variance",
            "Normal approximation to the difference in means",
            "Fixed horizon, no unplanned peeking",
        ],
    }


def sample_size_ratio(
    baseline_ratio: float,
    std_numerator: float,
    std_denominator: float,
    mean_denominator: float,
    cov_num_den: float,
    mde_absolute: float,
    alpha: float = 0.05,
    power: float = 0.80,
    alternative: str | HypothesisSide = HypothesisSide.TWO_SIDED,
    allocation: float = 0.5,
) -> dict[str, Any]:
    """Approximate sample size for a ratio metric via the delta method.

    Var(R) ≈ (1/μ_d^2) * (σ_n^2 + R^2 σ_d^2 - 2 R Cov(n,d)) / n_unit
    """
    if mean_denominator == 0:
        raise ValidationError("mean_denominator must be non-zero")
    var_ratio_unit = (
        std_numerator**2
        + (baseline_ratio**2) * (std_denominator**2)
        - 2 * baseline_ratio * cov_num_den
    ) / (mean_denominator**2)
    if var_ratio_unit <= 0:
        raise ValidationError("delta-method variance must be positive")
    result = sample_size_continuous(
        baseline_mean=baseline_ratio,
        std=float(np.sqrt(var_ratio_unit)),
        mde_absolute=mde_absolute,
        alpha=alpha,
        power=power,
        alternative=alternative,
        allocation=allocation,
    )
    result["metric_type"] = MetricType.RATIO.value
    result["formula"] = "delta_method_ratio_normal"
    result["unit_variance"] = var_ratio_unit
    result["assumptions"].append("Delta-method linearization of the ratio")
    return result


def mde_from_sample_size_binary(
    baseline_rate: float,
    n_control: int,
    n_treatment: int,
    alpha: float = 0.05,
    power: float = 0.80,
    alternative: str | HypothesisSide = HypothesisSide.TWO_SIDED,
) -> float:
    """Invert the binary sample-size formula to recover an approximate MDE."""
    alternative = HypothesisSide(alternative)
    z_a, z_b = _z(alpha, power, alternative)
    # Use baseline variance as a first-order approximation.
    se = np.sqrt(
        baseline_rate * (1 - baseline_rate) / n_control
        + baseline_rate * (1 - baseline_rate) / n_treatment
    )
    return float((z_a + z_b) * se)
