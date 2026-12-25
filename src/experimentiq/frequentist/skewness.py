"""When skewness breaks a t-test, and a permutation test that does not need normality.

The mean of a skewed metric is itself skewed in a small arm. Between arms of equal size
this cancels; between 1,800 and 200 users it does not, and the t-test then rejects far
too often in one direction. By the Edgeworth expansion of the t statistic, one tail of a
nominal 2.5% test is wrong by about ``0.085 * g``, where ``g`` is the skewness of the
difference in means. The limit below keeps that error under half a percentage point. It
equals the rule of Kohavi et al. (2014) that a mean needs ``355 * skewness**2`` units.

Beyond the limit the reference distribution comes from random reassignments of the same
values (Janssen, 1997). The test is exact when both arms have the same distribution, and
because the statistic is studentized it remains asymptotically valid for the means when
they do not (Chung and Romano, 2013).

References
----------
- Janssen, 1997, Statistics and Probability Letters 36.
- Chung and Romano, 2013, Annals of Statistics 41.
- Kohavi, Deng, Longbotham and Xu, 2014, KDD (rules of thumb for web experiments).
"""

from __future__ import annotations

import math

import numpy as np

from experimentiq.exceptions import ValidationError

MAX_SKEWNESS = 1 / math.sqrt(355)
MIN_REPLICATES = 1999
MAX_REPLICATES = 19_999
# The smallest one-sided level with 20 expected replicates beyond the critical value.
MIN_TAIL = 20 / (MAX_REPLICATES + 1)
_CHUNK_VALUES = 10_000_000


def difference_skewness(control: np.ndarray, treatment: np.ndarray) -> float:
    """Skewness of the difference in means if both arms had the pooled skewness.

    The pooled value uses all units, since a small arm alone rarely shows its skewness.
    """
    n_c, n_t = control.size, treatment.size
    centered = np.concatenate([control - control.mean(), treatment - treatment.mean()])
    variance = float(np.mean(centered**2))
    if variance == 0:
        return 0.0
    skewness = float(np.mean(centered**3)) / variance**1.5
    return float(skewness * (1 / n_t**2 - 1 / n_c**2) / (1 / n_t + 1 / n_c) ** 1.5)


def is_too_skewed(control: np.ndarray, treatment: np.ndarray) -> bool:
    return abs(difference_skewness(control, treatment)) > MAX_SKEWNESS


def permutation_t(
    control: np.ndarray, treatment: np.ndarray, tail: float, seed: int = 42
) -> np.ndarray:
    """Sorted Welch statistics under random reassignment of the pooled values.

    The number of replicates grows with the precision that ``tail`` needs.
    """
    if tail < MIN_TAIL:
        raise ValidationError(
            "the metric is too skewed for arms of such different size to be tested at this level"
        )
    replicates = max(MIN_REPLICATES, math.ceil(20 / tail) - 1)
    rng = np.random.default_rng([seed, control.size, treatment.size])
    swapped = treatment.size > control.size
    k = min(control.size, treatment.size)
    values = np.concatenate([control, treatment])
    values = values - values.mean()
    n, total, squares = values.size, values.sum(), float((values**2).sum())
    rest = n - k
    chunks = []
    done, step = 0, max(1, _CHUNK_VALUES // n)
    while done < replicates:
        rows = min(step, replicates - done)
        chosen = np.argpartition(rng.random((rows, n), dtype=np.float32), k, axis=1)[:, :k]
        small = values[chosen]
        sums = small.sum(axis=1)
        own = (small**2).sum(axis=1)
        mean_small, mean_rest = sums / k, (total - sums) / rest
        var_small = np.maximum(own - k * mean_small**2, 0) / (k - 1)
        var_rest = np.maximum(squares - own - rest * mean_rest**2, 0) / (rest - 1)
        se = np.sqrt(var_small / k + var_rest / rest)
        gap = mean_small - mean_rest
        chunks.append(np.divide(gap, se, out=np.sign(gap) * np.inf, where=se > 0))
        done += rows
    statistics = np.concatenate(chunks)
    return np.sort(-statistics if swapped else statistics)


def upper_tail_p(statistics: np.ndarray, observed: float) -> float:
    """Share of reassignments at least as large as ``observed``, counting the data itself."""
    at_least = statistics.size - int(np.searchsorted(statistics, observed, side="left"))
    return (at_least + 1) / (statistics.size + 1)


def lower_tail_p(statistics: np.ndarray, observed: float) -> float:
    at_most = int(np.searchsorted(statistics, observed, side="right"))
    return (at_most + 1) / (statistics.size + 1)


def critical_values(statistics: np.ndarray, tail: float) -> tuple[float, float]:
    """Values beyond which :func:`lower_tail_p` and :func:`upper_tail_p` are at most ``tail``."""
    rank = int(math.floor(tail * (statistics.size + 1) + 1e-9))
    return float(statistics[rank - 1]), float(statistics[statistics.size - rank])
