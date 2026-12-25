"""Score and exact inference for the difference of two proportions.

Every function takes counts and works on ``p_t - p_c`` (treatment minus control).

Score method
    The statistic is ``(d_hat - d0) / se(d0)``, where the standard error uses the
    maximum-likelihood rates under the constraint ``p_t - p_c = d0`` (Farrington and
    Manning, 1990). At ``d0 = 0`` it is the pooled two-proportion z statistic. The
    interval holds every ``d0`` that the test does not reject (Mee, 1984), so the
    test and the interval cannot disagree. The variance does not collapse to zero
    when an arm has no events, as it does for the Wald interval.

Exact method
    For small expected counts. Each rate gets a Clopper-Pearson bound with half of
    the error, and the bounds are subtracted. By the union bound the coverage is at
    least nominal for any sample size and any rates. The price is a wide interval.

References
----------
- Mee, 1984, Biometrics 40.
- Farrington and Manning, 1990, Statistics in Medicine 9.
- Newcombe, 1998, Statistics in Medicine 17 (comparison of eleven methods).
- Clopper and Pearson, 1934, Biometrika 26.
"""

from __future__ import annotations

import math

from scipy.optimize import brentq
from scipy.stats import beta, norm

# Cochran's rule. Below it the normal approximation is not used.
MIN_EXPECTED_COUNT = 5.0
# With arms of different size the statistic is skewed as well. One tail of a nominal 2.5%
# test is then wrong by about 0.028 times its skewness (Edgeworth expansion). The limit
# keeps the error under half a percentage point.
MAX_SCORE_SKEWNESS = 0.18
_EDGE = 1e-12


def constrained_rates(
    x_c: float, n_c: int, x_t: float, n_t: int, difference: float
) -> tuple[float, float]:
    """Maximum-likelihood ``(p_c, p_t)`` given ``p_t - p_c = difference``."""
    p_c, p_t, d = x_c / n_c, x_t / n_t, difference
    if d == 0:
        pooled = (x_c + x_t) / (n_c + n_t)
        return pooled, pooled
    # Closed-form root of the cubic likelihood equation, Farrington and Manning (1990).
    theta = n_c / n_t
    a = 1 + theta
    b = -(1 + theta + p_t + theta * p_c + d * (theta + 2))
    c = d * d + d * (2 * p_t + theta + 1) + p_t + theta * p_c
    e = -p_t * d * (1 + d)
    v = (b / (3 * a)) ** 3 - b * c / (6 * a * a) + e / (2 * a)
    u = math.copysign(math.sqrt(max((b / (3 * a)) ** 2 - c / (3 * a), 0.0)), v)
    ratio = 1.0 if u == 0 else max(-1.0, min(1.0, v / u**3))
    w = (math.pi + math.acos(ratio)) / 3
    rate_t = 2 * u * math.cos(w) - b / (3 * a)
    rate_t = min(max(rate_t, 0.0, d), 1.0, 1.0 + d)
    return min(max(rate_t - d, 0.0), 1.0), rate_t


def min_expected_count(
    x_c: float, n_c: int, x_t: float, n_t: int, difference: float = 0.0
) -> float:
    """Smallest expected cell count under ``p_t - p_c = difference``."""
    p_c, p_t = constrained_rates(x_c, n_c, x_t, n_t, difference)
    return min(n_c * p_c, n_c * (1 - p_c), n_t * p_t, n_t * (1 - p_t))


def score_approximation_ok(
    x_c: float, n_c: int, x_t: float, n_t: int, difference: float = 0.0
) -> bool:
    """Whether the normal approximation holds for the test of this difference."""
    if min_expected_count(x_c, n_c, x_t, n_t, difference) < MIN_EXPECTED_COUNT:
        return False
    p_c, p_t = constrained_rates(x_c, n_c, x_t, n_t, difference)
    v_c, v_t = p_c * (1 - p_c), p_t * (1 - p_t)
    third = v_t * (1 - 2 * p_t) / n_t**2 - v_c * (1 - 2 * p_c) / n_c**2
    return bool(abs(third) / (v_c / n_c + v_t / n_t) ** 1.5 <= MAX_SCORE_SKEWNESS)


def score_statistic(
    x_c: float, n_c: int, x_t: float, n_t: int, difference: float = 0.0
) -> tuple[float, float]:
    """``(z, standard error)`` of the score test of ``p_t - p_c = difference``."""
    p_c, p_t = constrained_rates(x_c, n_c, x_t, n_t, difference)
    se = math.sqrt(max(p_c * (1 - p_c) / n_c + p_t * (1 - p_t) / n_t, 0.0))
    distance = x_t / n_t - x_c / n_c - difference
    if se < _EDGE:
        return (0.0 if abs(distance) < _EDGE else math.copysign(math.inf, distance)), 0.0
    return distance / se, se


def score_interval(x_c: float, n_c: int, x_t: float, n_t: int, tail: float) -> tuple[float, float]:
    """Differences that a score test with error ``tail`` on each side does not reject."""
    crit = float(norm.isf(tail))
    estimate = x_t / n_t - x_c / n_c

    def bound(limit: float, target: float) -> float:
        def gap(d: float) -> float:
            z = score_statistic(x_c, n_c, x_t, n_t, d)[0]
            return max(-1e6, min(1e6, z)) - target

        if abs(estimate - limit) < 1e-8 or gap(limit) * gap(estimate) >= 0:
            return round(limit)  # the interval reaches the end of the scale
        return float(brentq(gap, *sorted((limit, estimate)), xtol=1e-10))

    return bound(-1 + 1e-9, crit), bound(1 - 1e-9, -crit)


def _clopper_pearson(x: float, n: int, tail: float) -> tuple[float, float]:
    low = 0.0 if x == 0 else float(beta.ppf(tail, x, n - x + 1))
    high = 1.0 if x == n else float(beta.isf(tail, x + 1, n - x))
    return low, high


def exact_interval(x_c: float, n_c: int, x_t: float, n_t: int, tail: float) -> tuple[float, float]:
    """Interval whose bounds are each wrong with probability at most ``tail``."""
    low_c, high_c = _clopper_pearson(x_c, n_c, tail / 2)
    low_t, high_t = _clopper_pearson(x_t, n_t, tail / 2)
    return low_t - high_c, high_t - low_c


def exact_upper_tail_p(x_c: float, n_c: int, x_t: float, n_t: int, difference: float) -> float:
    """p-value of H0: ``p_t - p_c <= difference`` that matches :func:`exact_interval`."""

    def gap(log_tail: float) -> float:
        return exact_interval(x_c, n_c, x_t, n_t, math.exp(log_tail))[0] - difference

    lowest, highest = math.log(1e-15), 0.0
    if gap(highest) <= 0:
        return 1.0
    if gap(lowest) > 0:
        return math.exp(lowest)
    return math.exp(brentq(gap, lowest, highest, xtol=1e-10))
