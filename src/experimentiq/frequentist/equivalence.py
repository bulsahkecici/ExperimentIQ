"""Non-inferiority and TOST equivalence tests.

A one-sided test at level alpha corresponds to a two-sided confidence
interval at level 1 - 2*alpha. Non-inferiority is shown when the lower
bound of that interval lies above -margin; equivalence (TOST) is shown when
the whole interval lies inside (-margin, +margin).

References
----------
- Schuirmann, 1987, Journal of Pharmacokinetics and Biopharmaceutics (TOST).
- Farrington and Manning, 1990, Statistics in Medicine (rates against a margin).
- Wellek, Testing Statistical Hypotheses of Equivalence and Noninferiority, 2010.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.stats import norm
from scipy.stats import t as student_t

from experimentiq.exceptions import InsufficientDataError, ValidationError
from experimentiq.frequentist.ratio import MIN_CLUSTERS_PER_ARM, delta_method_ratio
from experimentiq.frequentist.risk_difference import (
    exact_interval,
    exact_upper_tail_p,
    score_approximation_ok,
    score_interval,
    score_statistic,
)
from experimentiq.frequentist.skewness import (
    critical_values,
    is_too_skewed,
    permutation_t,
    upper_tail_p,
)
from experimentiq.types import Interval, TestResult


def _clean(values: np.ndarray) -> np.ndarray:
    arr = np.asarray(values, dtype=float)
    arr = arr[~np.isnan(arr)]
    if np.isinf(arr).any():
        raise ValidationError("the metric contains infinite values")
    return arr


def _mean_difference(c: np.ndarray, t: np.ndarray) -> tuple[float, float]:
    """Welch standard error and degrees of freedom."""
    v_c, v_t = c.var(ddof=1) / c.size, t.var(ddof=1) / t.size
    se = float(np.sqrt(v_c + v_t))
    denom = v_t**2 / (t.size - 1) + v_c**2 / (c.size - 1)
    df = float("inf") if denom == 0 else float((v_t + v_c) ** 2 / denom)
    return se, df


@dataclass(slots=True)
class _Comparison:
    """Difference in means or rates, and how to test it against a margin."""

    control: np.ndarray
    treatment: np.ndarray
    metric: str
    tail: float = 0.05
    estimate: float = field(init=False)
    se: float = field(init=False)
    df: float = field(init=False)
    # Permutation distribution of the t statistic, when the t distribution does not fit.
    reference: np.ndarray | None = field(init=False, default=None)

    def __post_init__(self) -> None:
        c, t = self.control, self.treatment
        if c.size < 2 or t.size < 2:
            raise InsufficientDataError("at least two observations per arm are required")
        if self.metric not in {"mean", "binary"}:
            raise ValidationError("metric must be 'mean' or 'binary'")
        self.estimate = float(t.mean() - c.mean())
        if self.metric == "mean":
            self.se, self.df = _mean_difference(c, t)
            if self.se > 0 and is_too_skewed(c, t):
                self.reference = permutation_t(c, t, self.tail)
            return
        if not np.isin(np.concatenate([c, t]), [0.0, 1.0]).all():
            raise ValidationError("binary metric must contain only 0/1 values")
        self.se, self.df = score_statistic(*self.counts)[1], float("inf")

    @property
    def counts(self) -> tuple[int, int, int, int]:
        c, t = self.control, self.treatment
        return int(c.sum()), int(c.size), int(t.sum()), int(t.size)

    def exceeds(self, difference: float) -> tuple[float, float | None, bool]:
        """Test H0: true difference <= ``difference``. Returns (p, statistic, exact)."""
        if self.metric == "binary":
            if not score_approximation_ok(*self.counts, difference):
                return exact_upper_tail_p(*self.counts, difference), None, True
            z = score_statistic(*self.counts, difference)[0]
            return float(norm.sf(z)), z, False
        distance = self.estimate - difference
        if self.se == 0:
            return (0.0 if distance > 0 else 1.0), None, False
        stat = distance / self.se
        if self.reference is not None:
            return upper_tail_p(self.reference, stat), float(stat), False
        tail = norm.sf(stat) if not np.isfinite(self.df) else student_t.sf(stat, self.df)
        return float(tail), float(stat), False

    def interval(self, alpha: float, exact: bool, label: str) -> Interval:
        """The ``1 - 2*alpha`` interval that matches :meth:`exceeds`."""
        if self.metric == "binary":
            method = "exact" if exact else "score"
            bounds = (exact_interval if exact else score_interval)(*self.counts, alpha)
            return Interval(*bounds, 1 - 2 * alpha, f"{method}_{label}")
        if self.reference is not None:
            lower, upper = critical_values(self.reference, alpha)
            bounds = (self.estimate - upper * self.se, self.estimate - lower * self.se)
            return Interval(*bounds, 1 - 2 * alpha, f"studentized_permutation_{label}")
        crit = norm.isf(alpha) if not np.isfinite(self.df) else student_t.isf(alpha, self.df)
        half = float(crit) * self.se
        return Interval(self.estimate - half, self.estimate + half, 1 - 2 * alpha, f"welch_{label}")

    def flipped(self) -> _Comparison:
        """The same comparison with the arms exchanged (difference changes sign)."""
        return _Comparison(self.treatment, self.control, self.metric, self.tail)


def non_inferiority(
    control: np.ndarray,
    treatment: np.ndarray,
    margin: float,
    alpha: float = 0.05,
    metric: str = "mean",
) -> TestResult:
    """H0: treatment - control <= -margin (higher values are better).

    Non-inferiority is declared when the one-sided p-value is below
    ``alpha``, equivalently when the lower bound of the reported
    ``1 - 2*alpha`` interval exceeds ``-margin``.

    Rates (``metric="binary"``) use the Farrington-Manning score test, or an exact
    bound when a cell is expected to hold fewer than 5 units.
    """
    if not margin >= 0 or not np.isfinite(margin):
        raise ValidationError("margin must be non-negative")
    test = _Comparison(_clean(control), _clean(treatment), metric, alpha)
    p_value, stat, exact = test.exceeds(-margin)
    return TestResult(
        method="non_inferiority",
        estimand="difference_vs_margin",
        estimate=test.estimate,
        statistic=stat,
        p_value=p_value,
        ci=test.interval(alpha, exact, f"one_sided_{alpha:g}"),
        n_control=int(test.control.size),
        n_treatment=int(test.treatment.size),
        alternative="greater",
        extras={
            "margin": margin,
            "non_inferior": bool(p_value < alpha),
            "df": test.df if np.isfinite(test.df) else None,
            "se": test.se,
            "exact": exact,
        },
        assumptions=["Pre-specified margin", "Higher values are better", "Independent units"],
    )


def cluster_non_inferiority(
    control_total: np.ndarray,
    control_size: np.ndarray,
    treatment_total: np.ndarray,
    treatment_size: np.ndarray,
    margin: float,
    alpha: float = 0.05,
) -> TestResult:
    """Non-inferiority of a mean or rate when whole clusters were randomized.

    Each cluster gives the total of the metric and the number of users behind it. The
    estimate is the difference in user-level means (higher is better). Its variance
    comes from the variation between clusters, so clusters may differ in size.
    """
    if not margin >= 0 or not np.isfinite(margin):
        raise ValidationError("margin must be non-negative")
    test = delta_method_ratio(
        control_total,
        control_size,
        treatment_total,
        treatment_size,
        alpha=alpha,
        alternative="greater",
        clusters=True,
    )
    assert test.ci is not None
    se, df = test.extras["se"], test.extras["df"]
    distance = test.estimate + margin
    if se == 0:
        stat, p_value = None, 0.0 if distance > 0 else 1.0
    else:
        stat = distance / se
        p_value = float(norm.sf(stat) if df is None else student_t.sf(stat, df))
    enough = min(test.n_control, test.n_treatment) >= MIN_CLUSTERS_PER_ARM
    test.method = "cluster_non_inferiority"
    test.estimand = "difference_vs_margin"
    test.statistic, test.p_value = stat, p_value
    test.assumptions = ["Pre-specified margin", "Independent clusters"]
    test.extras |= {"margin": margin, "non_inferior": bool(p_value < alpha and enough)}
    return test


def tost_equivalence(
    control: np.ndarray,
    treatment: np.ndarray,
    margin: float,
    alpha: float = 0.05,
    metric: str = "mean",
) -> TestResult:
    """Two one-sided tests for equivalence within ±margin.

    Equivalence is declared when both one-sided tests reject at ``alpha``.
    The reported interval has level ``1 - 2*alpha`` (90% for alpha = 0.05),
    which is the interval that matches the TOST decision.
    """
    if margin <= 0:
        raise ValidationError("equivalence margin must be positive")
    test = _Comparison(_clean(control), _clean(treatment), metric, alpha)
    p_lower, _, exact_lower = test.exceeds(-margin)
    p_upper, _, exact_upper = test.flipped().exceeds(-margin)
    p_value = max(p_lower, p_upper)
    return TestResult(
        method="tost_equivalence",
        estimand="equivalence_within_margin",
        estimate=test.estimate,
        statistic=None,
        p_value=p_value,
        ci=test.interval(alpha, exact_lower or exact_upper, "tost"),
        n_control=int(test.control.size),
        n_treatment=int(test.treatment.size),
        alternative="equivalence",
        extras={
            "margin": margin,
            "p_lower": p_lower,
            "p_upper": p_upper,
            "equivalent": bool(p_value < alpha),
            "df": test.df if np.isfinite(test.df) else None,
        },
        assumptions=["Pre-specified equivalence margin", "TOST", "Independent units"],
    )
