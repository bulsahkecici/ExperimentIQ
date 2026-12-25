"""Delta-method inference for ratio metrics.

For R = N / D, the first-order variance is
Var(R) ≈ (1/μ_D^2) * (Var(N) + R^2 Var(D) - 2 R Cov(N, D)) / n.

Reference: Deng, Knoblich, Lu, "Applying the Delta Method in Metric Analytics",
KDD 2018.
"""

from __future__ import annotations

import numpy as np
from scipy.stats import norm
from scipy.stats import t as student_t

from experimentiq.exceptions import InsufficientDataError, ValidationError
from experimentiq.frequentist.skewness import is_too_skewed
from experimentiq.types import HypothesisSide, Interval, TestResult

# Below these sizes the linearization cannot support a SHIP decision.
MIN_UNITS_PER_ARM = 30
MIN_CLUSTERS_PER_ARM = 10


def _ratio_stats(num: np.ndarray, den: np.ndarray) -> tuple[float, float, int, np.ndarray]:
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
    return ratio, var, int(num.size), residual / mu_d


def welch_df(v_c: float, n_c: int, v_t: float, n_t: int) -> float:
    """Welch-Satterthwaite degrees of freedom; infinite when there is no variance."""
    denominator = v_c**2 / (n_c - 1) + v_t**2 / (n_t - 1)
    return float("inf") if denominator == 0 else float((v_c + v_t) ** 2 / denominator)


def delta_method_ratio(
    control_num: np.ndarray,
    control_den: np.ndarray,
    treatment_num: np.ndarray,
    treatment_den: np.ndarray,
    alpha: float = 0.05,
    alternative: str | HypothesisSide = HypothesisSide.TWO_SIDED,
    clusters: bool = False,
) -> TestResult:
    """Difference in ratios of sums, treatment minus control.

    With ``clusters=True`` each value is the total of one cluster. There are usually
    few of them, so the t distribution with Welch-Satterthwaite degrees of freedom
    replaces the normal one.
    """
    alternative = HypothesisSide(alternative)
    r_c, v_c, n_c, values_c = _ratio_stats(
        np.asarray(control_num, float), np.asarray(control_den, float)
    )
    r_t, v_t, n_t, values_t = _ratio_stats(
        np.asarray(treatment_num, float), np.asarray(treatment_den, float)
    )
    diff = r_t - r_c
    se = float(np.sqrt(v_c + v_t))
    if se > 0:
        z = diff / se
    elif diff == 0:
        z = 0.0
    else:  # no sampling variability but a real difference
        z = float(np.sign(diff) * np.inf)
    df = welch_df(v_c, n_c, v_t, n_t) if clusters else float("inf")
    null = student_t(df) if np.isfinite(df) else norm
    if alternative == HypothesisSide.TWO_SIDED:
        p_value = float(2 * null.sf(abs(z)))
    elif alternative == HypothesisSide.GREATER:
        p_value = float(null.sf(z))
    else:
        p_value = float(null.cdf(z))
    one_sided = alternative != HypothesisSide.TWO_SIDED
    critical = float(null.isf(alpha if one_sided else alpha / 2))
    needed = MIN_CLUSTERS_PER_ARM if clusters else MIN_UNITS_PER_ARM
    valid = min(n_c, n_t) >= needed
    warnings = []
    if not valid:
        name = "clusters" if clusters else "units"
        warnings.append(f"Fewer than {needed} {name} in an arm: the interval is not reliable.")
    if se > 0 and is_too_skewed(values_c, values_t):
        valid = False
        warnings.append(
            "The metric is too skewed for arms of such different size: the interval is not "
            "reliable. Use arms of similar size."
        )
    return TestResult(
        method="delta_method_ratio",
        estimand="difference_in_ratios",
        estimate=diff,
        statistic=float(z) if np.isfinite(z) else None,
        p_value=p_value,
        ci=Interval(
            diff - critical * se,
            diff + critical * se,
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
        warnings=warnings,
        extras={
            "ratio_control": r_c,
            "ratio_treatment": r_t,
            "se": se,
            "df": df if np.isfinite(df) else None,
            "valid_approximation": valid,
        },
    )
