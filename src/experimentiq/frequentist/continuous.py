"""Tests for continuous, count, and revenue metrics.

Welch's t-test compares means and does not assume equal variances.
Mann-Whitney U tests stochastic dominance, P(T > C) + 0.5 P(T = C).
It is not a median test unless additional shape assumptions hold.

References
----------
- Welch, 1947, Biometrika.
- Mann and Whitney, 1947.
- Fay and Proschan, 2010, Statistics Surveys (Mann-Whitney interpretation).
"""

from __future__ import annotations

import numpy as np
from scipy.stats import mannwhitneyu, ttest_ind

from experimentiq.exceptions import InsufficientDataError, ValidationError
from experimentiq.frequentist.effect_size import cohens_d, hedges_g
from experimentiq.frequentist.skewness import (
    MIN_TAIL,
    critical_values,
    is_too_skewed,
    lower_tail_p,
    permutation_t,
    upper_tail_p,
)
from experimentiq.types import HypothesisSide, Interval, TestResult

# Below this size a t-test on a skewed metric cannot support a SHIP decision.
MIN_UNITS_PER_ARM = 30


def _clean(values: np.ndarray) -> np.ndarray:
    arr = np.asarray(values, dtype=float)
    arr = arr[~np.isnan(arr)]
    if np.isinf(arr).any():
        raise ValidationError("the metric contains infinite values")
    if arr.size == 0:
        raise InsufficientDataError("empty sample")
    return arr


def welch_ttest(
    control: np.ndarray,
    treatment: np.ndarray,
    alternative: str | HypothesisSide = HypothesisSide.TWO_SIDED,
    alpha: float = 0.05,
    exact_if_skewed: bool = False,
) -> TestResult:
    """Welch's t-test and interval for the difference in means.

    With ``exact_if_skewed=True`` a studentized permutation test replaces the t
    distribution when the arms differ in size and the metric is too skewed for it; see
    :mod:`experimentiq.frequentist.skewness`. Otherwise only a warning is added.
    """
    alternative = HypothesisSide(alternative)
    c, t = _clean(control), _clean(treatment)
    if c.size < 2 or t.size < 2:
        raise InsufficientDataError("Welch t-test requires at least two observations per arm")
    scipy_alt = {"two-sided": "two-sided", "greater": "greater", "less": "less"}[alternative.value]
    stat, p_value = ttest_ind(t, c, equal_var=False, alternative=scipy_alt)
    diff = float(t.mean() - c.mean())
    se = float(np.sqrt(t.var(ddof=1) / t.size + c.var(ddof=1) / c.size))
    # Welch-Satterthwaite df
    v_t, v_c = t.var(ddof=1) / t.size, c.var(ddof=1) / c.size
    denom = v_t**2 / (t.size - 1) + v_c**2 / (c.size - 1)
    df = float("inf") if denom == 0 else (v_t + v_c) ** 2 / denom
    from scipy.stats import t as student_t

    one_sided = alternative != HypothesisSide.TWO_SIDED
    tail = alpha if one_sided else alpha / 2
    t_crit = float(student_t.ppf(1 - tail, df if np.isfinite(df) else 1e9))
    warnings = []
    if c.var(ddof=1) == 0 and t.var(ddof=1) == 0:
        warnings.append("Zero variance in both arms.")
        p_value = 1.0 if diff == 0 else 0.0
        stat = 0.0 if diff == 0 else float(np.sign(diff) * np.inf)
    valid = min(c.size, t.size) >= MIN_UNITS_PER_ARM
    if not valid:
        warnings.append(
            f"Fewer than {MIN_UNITS_PER_ARM} units in an arm: the t-test relies on normally "
            "distributed outcomes, which cannot be checked at this size."
        )
    method, interval_method = "welch_ttest", "welch"
    low, high = diff - t_crit * se, diff + t_crit * se
    if se > 0 and is_too_skewed(c, t):
        if exact_if_skewed and tail >= MIN_TAIL:
            method = interval_method = "studentized_permutation"
            reference = permutation_t(c, t, tail)
            lower, upper = critical_values(reference, tail)
            low, high = diff - upper * se, diff - lower * se
            below, above = lower_tail_p(reference, diff / se), upper_tail_p(reference, diff / se)
            p_value = {"two-sided": min(1.0, 2 * min(below, above)), "greater": above}.get(
                alternative.value, below
            )
            warnings.append(
                "The metric is skewed and the arms differ in size, so the t-test is not "
                "reliable. A studentized permutation test was used instead."
            )
        else:
            valid = valid and not exact_if_skewed
            warnings.append(
                "The metric is skewed and the arms differ in size: the t-test rejects too "
                "often in the direction of the smaller arm."
            )
    return TestResult(
        method=method,
        estimand="difference_in_means",
        estimate=diff,
        statistic=float(stat),
        p_value=float(p_value),
        ci=Interval(
            low,
            high,
            1 - 2 * alpha if one_sided else 1 - alpha,
            f"{interval_method}_one_sided_bound" if one_sided else interval_method,
        ),
        n_control=int(c.size),
        n_treatment=int(t.size),
        alternative=alternative.value,
        assumptions=["Independent units", "Finite variance"]
        + (["Approximate normality of the mean"] if method == "welch_ttest" else []),
        warnings=warnings,
        extras={
            "mean_control": float(c.mean()),
            "mean_treatment": float(t.mean()),
            "df": float(df),
            "cohens_d": cohens_d(c, t),
            "hedges_g": hedges_g(c, t),
            "valid_approximation": valid,
        },
    )


def mann_whitney(
    control: np.ndarray,
    treatment: np.ndarray,
    alternative: str | HypothesisSide = HypothesisSide.TWO_SIDED,
) -> TestResult:
    alternative = HypothesisSide(alternative)
    c, t = _clean(control), _clean(treatment)
    scipy_alt = {"two-sided": "two-sided", "greater": "greater", "less": "less"}[alternative.value]
    stat, p_value = mannwhitneyu(t, c, alternative=scipy_alt, method="asymptotic")
    # Common language effect size / stochastic superiority
    # U/(n_t n_c) estimates P(T > C) + 0.5 P(equal)
    cles = float(stat / (t.size * c.size))
    return TestResult(
        method="mann_whitney_u",
        estimand="stochastic_superiority",
        estimate=cles,
        statistic=float(stat),
        p_value=float(p_value),
        ci=None,
        n_control=int(c.size),
        n_treatment=int(t.size),
        alternative=alternative.value,
        assumptions=["Independent units", "Ordinal or continuous outcomes"],
        warnings=[
            "Mann-Whitney is not a test of medians unless the two distributions have the same shape."
        ],
        extras={
            "common_language_effect_size": cles,
            "median_control": float(np.median(c)),
            "median_treatment": float(np.median(t)),
        },
    )


def permutation_test(
    control: np.ndarray,
    treatment: np.ndarray,
    n_permutations: int = 2000,
    seed: int = 42,
    alternative: str | HypothesisSide = HypothesisSide.TWO_SIDED,
    statistic: str = "mean_diff",
) -> TestResult:
    alternative = HypothesisSide(alternative)
    c, t = _clean(control), _clean(treatment)
    rng = np.random.default_rng(seed)
    observed = (
        float(t.mean() - c.mean())
        if statistic == "mean_diff"
        else float(np.median(t) - np.median(c))
    )
    pooled = np.concatenate([c, t])
    n_c = c.size
    null = np.empty(n_permutations)
    for i in range(n_permutations):
        rng.shuffle(pooled)
        left, right = pooled[:n_c], pooled[n_c:]
        null[i] = (
            (right.mean() - left.mean())
            if statistic == "mean_diff"
            else (np.median(right) - np.median(left))
        )
    if alternative == HypothesisSide.TWO_SIDED:
        p_value = float((np.abs(null) >= abs(observed)).mean())
    elif alternative == HypothesisSide.GREATER:
        p_value = float((null >= observed).mean())
    else:
        p_value = float((null <= observed).mean())
    # Add-one smoothing avoids zero p-values from finite Monte Carlo.
    p_value = (p_value * n_permutations + 1) / (n_permutations + 1)
    return TestResult(
        method="permutation_test",
        estimand="difference_in_means" if statistic == "mean_diff" else "difference_in_medians",
        estimate=observed,
        statistic=observed,
        p_value=p_value,
        ci=None,
        n_control=int(c.size),
        n_treatment=int(t.size),
        alternative=alternative.value,
        assumptions=["Exchangeability under the sharp null", "Independent units"],
        extras={"n_permutations": n_permutations, "seed": seed},
    )
