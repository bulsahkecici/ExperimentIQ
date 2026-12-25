"""Tests for binary conversion metrics.

:func:`two_proportion_test` is what the pipeline uses. It chooses by the *expected*
cell counts under the null hypothesis:

- all at least 5: the pooled z-test with the score interval, its exact dual;
- otherwise: Fisher's exact test with an exact interval for the difference.

Both branches report the difference in rates. Fisher's own estimate is an odds ratio,
which is a different estimand; only its p-value is used, because "odds ratio = 1" and
"difference = 0" are the same hypothesis.

Two-proportion z-test
---------------------
H0: p_t - p_c = 0
Pooled SE is used for the hypothesis test; the unpooled SE is used for the
Wald confidence interval of the difference.

Assumptions: independent units, adequate expected counts, fixed horizon.
Not appropriate for clustered or repeated event rows without aggregation.

References: Fleiss, Levin, Paik; Agresti, Categorical Data Analysis.
"""

from __future__ import annotations

import numpy as np
from scipy.stats import chi2_contingency, norm
from scipy.stats import fisher_exact as scipy_fisher

from experimentiq.exceptions import InsufficientDataError, ValidationError
from experimentiq.frequentist.risk_difference import (
    exact_interval,
    min_expected_count,
    score_approximation_ok,
    score_interval,
)
from experimentiq.types import HypothesisSide, Interval, TestResult


def _as_binary(values: np.ndarray) -> np.ndarray:
    """Return the non-missing 0/1 observations.

    Missing outcomes are dropped so that counts, rates, and sample sizes all
    refer to the same observed units. Callers that care about differential
    missingness should run the data-quality checks first.
    """
    arr = np.asarray(values, dtype=float)
    arr = arr[~np.isnan(arr)]
    if arr.size == 0:
        raise InsufficientDataError("empty sample")
    if not np.all(np.isin(np.unique(arr), [0.0, 1.0])):
        raise ValidationError("binary metric must contain only 0/1 values")
    return arr


def two_proportion_ztest(
    control: np.ndarray,
    treatment: np.ndarray,
    alternative: str | HypothesisSide = HypothesisSide.TWO_SIDED,
    alpha: float = 0.05,
) -> TestResult:
    c = _as_binary(control)
    t = _as_binary(treatment)
    return two_proportion_ztest_counts(
        int(c.sum()), int(c.size), int(t.sum()), int(t.size), alternative=alternative, alpha=alpha
    )


def two_proportion_ztest_counts(
    conversions_control: int,
    n_control: int,
    conversions_treatment: int,
    n_treatment: int,
    alternative: str | HypothesisSide = HypothesisSide.TWO_SIDED,
    alpha: float = 0.05,
) -> TestResult:
    """Two-proportion z-test from sufficient statistics (counts)."""
    alternative = HypothesisSide(alternative)
    n_c, n_t = int(n_control), int(n_treatment)
    if n_c < 1 or n_t < 1:
        raise InsufficientDataError("both arms need at least one observation")
    if not (0 <= conversions_control <= n_c and 0 <= conversions_treatment <= n_t):
        raise ValidationError("conversions must lie between 0 and n")
    x_c, x_t = float(conversions_control), float(conversions_treatment)
    p_c, p_t = x_c / n_c, x_t / n_t
    diff = p_t - p_c
    pooled = (x_c + x_t) / (n_c + n_t)
    se_pooled = np.sqrt(pooled * (1 - pooled) * (1 / n_c + 1 / n_t))
    se_unpooled = np.sqrt(p_c * (1 - p_c) / n_c + p_t * (1 - p_t) / n_t)
    warnings: list[str] = []
    expected = min_expected_count(x_c, n_c, x_t, n_t)
    valid = score_approximation_ok(x_c, n_c, x_t, n_t)
    if not valid:
        warnings.append(
            f"The smallest expected cell count is {expected:.2g}, too low for arms of this size: "
            "the normal approximation is not reliable; use an exact test."
        )
    if se_pooled == 0:
        z = 0.0 if diff == 0 else np.inf * np.sign(diff)
        p_value = 1.0 if diff == 0 else 0.0
    else:
        z = diff / se_pooled
        if alternative == HypothesisSide.TWO_SIDED:
            p_value = float(2 * norm.sf(abs(z)))
        elif alternative == HypothesisSide.GREATER:
            p_value = float(norm.sf(z))
        else:
            p_value = float(norm.cdf(z))
    # A one-sided test at level alpha is reported with the 1 - 2*alpha interval,
    # whose relevant bound is the one-sided 1 - alpha confidence bound.
    one_sided = alternative != HypothesisSide.TWO_SIDED
    z_crit = float(norm.ppf(1 - alpha)) if one_sided else float(norm.ppf(1 - alpha / 2))
    ci = Interval(
        low=float(diff - z_crit * se_unpooled),
        high=float(diff + z_crit * se_unpooled),
        level=1 - 2 * alpha if one_sided else 1 - alpha,
        method="wald_unpooled_one_sided_bound" if one_sided else "wald_unpooled",
    )
    rel = None if p_c == 0 else diff / p_c
    return TestResult(
        method="two_proportion_ztest",
        estimand="difference_in_conversion_rates",
        estimate=float(diff),
        statistic=float(z) if np.isfinite(z) else None,
        p_value=p_value,
        ci=ci,
        n_control=n_c,
        n_treatment=n_t,
        alternative=alternative.value,
        assumptions=[
            "Independent randomization units",
            "Binary outcomes",
            "Normal approximation",
        ],
        warnings=warnings,
        extras={
            "p_control": p_c,
            "p_treatment": p_t,
            "absolute_lift": float(diff),
            "relative_lift": None if rel is None else float(rel),
            "se_pooled": float(se_pooled),
            "se_unpooled": float(se_unpooled),
            "min_expected_count": float(expected),
            "valid_approximation": valid,
        },
    )


def two_proportion_test(
    control: np.ndarray,
    treatment: np.ndarray,
    alternative: str | HypothesisSide = HypothesisSide.TWO_SIDED,
    alpha: float = 0.05,
) -> TestResult:
    """Test two rates with a method that is valid at the given sample size."""
    c = _as_binary(control)
    t = _as_binary(treatment)
    return two_proportion_test_counts(
        int(c.sum()), int(c.size), int(t.sum()), int(t.size), alternative=alternative, alpha=alpha
    )


def two_proportion_test_counts(
    conversions_control: int,
    n_control: int,
    conversions_treatment: int,
    n_treatment: int,
    alternative: str | HypothesisSide = HypothesisSide.TWO_SIDED,
    alpha: float = 0.05,
) -> TestResult:
    """:func:`two_proportion_test` from counts."""
    alternative = HypothesisSide(alternative)
    counts = (conversions_control, n_control, conversions_treatment, n_treatment)
    result = two_proportion_ztest_counts(*counts, alternative=alternative, alpha=alpha)
    one_sided = alternative != HypothesisSide.TWO_SIDED
    tail = alpha if one_sided else alpha / 2
    level = 1 - 2 * tail
    if result.extras["valid_approximation"]:
        result.ci = Interval(*score_interval(*counts, tail), level, "score")
        return result

    x_c, n_c, x_t, n_t = counts
    table = [[x_t, n_t - x_t], [x_c, n_c - x_c]]
    result.method = "fisher_exact"
    result.statistic = None
    result.p_value = min(1.0, float(scipy_fisher(table, alternative=alternative.value)[1]))
    result.ci = Interval(*exact_interval(*counts, tail), level, "exact_clopper_pearson_difference")
    result.assumptions = ["Independent randomization units", "Binary outcomes"]
    result.warnings = [
        f"The smallest expected cell count is {result.extras['min_expected_count']:.2g}, too low "
        "for arms of this size: an exact test and a conservative exact interval are used instead "
        "of the normal approximation."
    ]
    result.extras["valid_approximation"] = True
    return result


def chi_square_test(control: np.ndarray, treatment: np.ndarray) -> TestResult:
    c = _as_binary(control)
    t = _as_binary(treatment)
    table = np.array(
        [
            [int((c == 0).sum()), int((c == 1).sum())],
            [int((t == 0).sum()), int((t == 1).sum())],
        ]
    )
    chi2, p_value, _, expected = chi2_contingency(table, correction=False)
    p_c, p_t = float(c.mean()), float(t.mean())
    return TestResult(
        method="chi_square_test",
        estimand="association_variant_conversion",
        estimate=p_t - p_c,
        statistic=float(chi2),
        p_value=float(p_value),
        ci=None,
        n_control=int(c.size),
        n_treatment=int(t.size),
        alternative="two-sided",
        assumptions=["Independent units", "Adequate expected cell counts"],
        extras={"contingency_table": table.tolist(), "expected": expected.tolist()},
    )


def fisher_exact(
    control: np.ndarray, treatment: np.ndarray, alternative: str = "two-sided"
) -> TestResult:
    c = _as_binary(control)
    t = _as_binary(treatment)
    table = np.array(
        [
            [int((c == 1).sum()), int((c == 0).sum())],
            [int((t == 1).sum()), int((t == 0).sum())],
        ]
    )
    odds, p_value = scipy_fisher(table, alternative=alternative)
    p_c, p_t = float(c.mean()) if c.size else 0.0, float(t.mean()) if t.size else 0.0
    return TestResult(
        method="fisher_exact",
        estimand="difference_in_conversion_rates",
        estimate=p_t - p_c,
        statistic=float(odds) if np.isfinite(odds) else None,
        p_value=float(p_value),
        ci=None,
        n_control=int(c.size),
        n_treatment=int(t.size),
        alternative=alternative,
        assumptions=["Independent units", "Exact hypergeometric null"],
        extras={"odds_ratio": float(odds) if np.isfinite(odds) else None, "table": table.tolist()},
    )
