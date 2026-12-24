"""Non-inferiority and TOST equivalence tests.

A one-sided test at level alpha corresponds to a two-sided confidence
interval at level 1 - 2*alpha. Non-inferiority is shown when the lower
bound of that interval lies above -margin; equivalence (TOST) is shown when
the whole interval lies inside (-margin, +margin).

References
----------
- Schuirmann, 1987, Journal of Pharmacokinetics and Biopharmaceutics (TOST).
- Wellek, Testing Statistical Hypotheses of Equivalence and Noninferiority, 2010.
"""

from __future__ import annotations

import numpy as np
from scipy.stats import norm
from scipy.stats import t as student_t

from experimentiq.exceptions import InsufficientDataError, ValidationError
from experimentiq.types import Interval, TestResult


def _clean(values: np.ndarray) -> np.ndarray:
    arr = np.asarray(values, dtype=float)
    return arr[~np.isnan(arr)]


def _difference_and_se(c: np.ndarray, t: np.ndarray, metric: str) -> tuple[float, float, float]:
    """Return (difference, standard error, degrees of freedom).

    ``df`` is ``inf`` for the binary Wald approximation and the
    Welch-Satterthwaite value for means.
    """
    if c.size < 2 or t.size < 2:
        raise InsufficientDataError("at least two observations per arm are required")
    diff = float(t.mean() - c.mean())
    if metric == "binary":
        p_c, p_t = float(c.mean()), float(t.mean())
        se = float(np.sqrt(p_c * (1 - p_c) / c.size + p_t * (1 - p_t) / t.size))
        return diff, se, float("inf")
    if metric != "mean":
        raise ValidationError("metric must be 'mean' or 'binary'")
    v_c, v_t = c.var(ddof=1) / c.size, t.var(ddof=1) / t.size
    se = float(np.sqrt(v_c + v_t))
    denom = v_t**2 / (t.size - 1) + v_c**2 / (c.size - 1)
    df = float("inf") if denom == 0 else float((v_t + v_c) ** 2 / denom)
    return diff, se, df


def _upper_tail(stat: float, df: float) -> float:
    return float(norm.sf(stat)) if not np.isfinite(df) else float(student_t.sf(stat, df))


def _critical(alpha: float, df: float) -> float:
    return (
        float(norm.ppf(1 - alpha)) if not np.isfinite(df) else float(student_t.ppf(1 - alpha, df))
    )


def _one_sided_p(distance: float, se: float, df: float) -> tuple[float, float | None]:
    """p-value for H0: distance <= 0 against H1: distance > 0."""
    if se == 0:
        return (0.0 if distance > 0 else 1.0), None
    stat = distance / se
    return _upper_tail(stat, df), float(stat)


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
    """
    if margin < 0:
        raise ValidationError("margin must be non-negative")
    c, t = _clean(control), _clean(treatment)
    diff, se, df = _difference_and_se(c, t, metric)
    p_value, stat = _one_sided_p(diff + margin, se, df)
    crit = _critical(alpha, df)
    method = "wald" if metric == "binary" else "welch"
    ci = Interval(
        diff - crit * se, diff + crit * se, 1 - 2 * alpha, f"{method}_one_sided_{alpha:g}"
    )
    return TestResult(
        method="non_inferiority",
        estimand="difference_vs_margin",
        estimate=diff,
        statistic=stat,
        p_value=p_value,
        ci=ci,
        n_control=int(c.size),
        n_treatment=int(t.size),
        alternative="greater",
        extras={
            "margin": margin,
            "non_inferior": bool(p_value < alpha),
            "df": df if np.isfinite(df) else None,
            "se": se,
        },
        assumptions=["Pre-specified margin", "Higher values are better", "Independent units"],
    )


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
    c, t = _clean(control), _clean(treatment)
    diff, se, df = _difference_and_se(c, t, metric)
    p_lower, _ = _one_sided_p(diff + margin, se, df)
    p_upper, _ = _one_sided_p(margin - diff, se, df)
    p_value = max(p_lower, p_upper)
    crit = _critical(alpha, df)
    method = "wald" if metric == "binary" else "welch"
    ci = Interval(diff - crit * se, diff + crit * se, 1 - 2 * alpha, f"{method}_tost")
    return TestResult(
        method="tost_equivalence",
        estimand="equivalence_within_margin",
        estimate=diff,
        statistic=None,
        p_value=p_value,
        ci=ci,
        n_control=int(c.size),
        n_treatment=int(t.size),
        alternative="equivalence",
        extras={
            "margin": margin,
            "p_lower": p_lower,
            "p_upper": p_upper,
            "equivalent": bool(p_value < alpha),
            "df": df if np.isfinite(df) else None,
        },
        assumptions=["Pre-specified equivalence margin", "TOST", "Independent units"],
    )
