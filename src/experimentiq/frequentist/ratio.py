"""Delta-method inference for ratio metrics.

For R = N / D, the first-order variance is
Var(R) ≈ (1/μ_D^2) * (Var(N) + R^2 Var(D) - 2 R Cov(N, D)) / n.

Reference: Deng, Knoblich, Lu, "Applying the Delta Method in Metric Analytics",
KDD 2018.
"""

from __future__ import annotations

import numpy as np
from scipy.stats import norm

from experimentiq.exceptions import InsufficientDataError, ValidationError
from experimentiq.types import HypothesisSide, Interval, TestResult


def _ratio_stats(num: np.ndarray, den: np.ndarray) -> tuple[float, float, int]:
    if num.size != den.size:
        raise ValidationError("numerator and denominator must align")
    if num.size < 2:
        raise InsufficientDataError("ratio metric requires at least two units")
    # Individual denominators may be zero (for example users without orders);
    # the ratio of sums and its linearization only need a positive mean.
    if den.sum() <= 0:
        raise ValidationError("ratio denominator must have a positive total")
    ratio = float(num.sum() / den.sum())
    # Unit-level linearization residuals
    mu_d = den.mean()
    residual = num - ratio * den
    var = float(residual.var(ddof=1) / (num.size * mu_d**2))
    return ratio, var, int(num.size)


def delta_method_ratio(
    control_num: np.ndarray,
    control_den: np.ndarray,
    treatment_num: np.ndarray,
    treatment_den: np.ndarray,
    alpha: float = 0.05,
    alternative: str | HypothesisSide = HypothesisSide.TWO_SIDED,
) -> TestResult:
    alternative = HypothesisSide(alternative)
    r_c, v_c, n_c = _ratio_stats(np.asarray(control_num, float), np.asarray(control_den, float))
    r_t, v_t, n_t = _ratio_stats(np.asarray(treatment_num, float), np.asarray(treatment_den, float))
    diff = r_t - r_c
    se = float(np.sqrt(v_c + v_t))
    if se > 0:
        z = diff / se
    elif diff == 0:
        z = 0.0
    else:  # no sampling variability but a real difference
        z = float(np.sign(diff) * np.inf)
    if alternative == HypothesisSide.TWO_SIDED:
        p_value = float(2 * norm.sf(abs(z)))
    elif alternative == HypothesisSide.GREATER:
        p_value = float(norm.sf(z))
    else:
        p_value = float(norm.cdf(z))
    one_sided = alternative != HypothesisSide.TWO_SIDED
    z_crit = float(norm.ppf(1 - alpha)) if one_sided else float(norm.ppf(1 - alpha / 2))
    return TestResult(
        method="delta_method_ratio",
        estimand="difference_in_ratios",
        estimate=diff,
        statistic=float(z) if np.isfinite(z) else None,
        p_value=p_value,
        ci=Interval(
            diff - z_crit * se,
            diff + z_crit * se,
            1 - 2 * alpha if one_sided else 1 - alpha,
            "delta_method_one_sided_bound" if one_sided else "delta_method",
        ),
        n_control=n_c,
        n_treatment=n_t,
        alternative=alternative.value,
        assumptions=[
            "Independent units",
            "Delta-method linearization",
            "Positive mean denominator",
        ],
        extras={"ratio_control": r_c, "ratio_treatment": r_t, "se": se},
    )
