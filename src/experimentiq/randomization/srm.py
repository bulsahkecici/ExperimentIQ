"""Sample Ratio Mismatch tests.

SRM compares realized assignment counts with the planned allocation using a
chi-square goodness-of-fit test. A failed SRM check invalidates the usual
randomization inference and blocks a ship recommendation.

Reference: Fabijan et al., "Diagnosing Sample Ratio Mismatch in Online
Controlled Experiments", KDD 2019.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np
from scipy.stats import chisquare

from experimentiq.exceptions import ValidationError


def sample_ratio_mismatch(
    observed_counts: Mapping[str, int] | Sequence[int],
    expected_ratios: Mapping[str, float] | Sequence[float],
    alpha: float = 0.001,
) -> dict[str, Any]:
    """Run an SRM chi-square test.

    The default alpha is 0.001, which is conventional for SRM because a
    0.05 threshold produces too many operational false alarms on large
    samples. Callers may override it, but the decision engine treats a
    failed SRM as a validity failure.
    """
    if isinstance(observed_counts, Mapping):
        labels = list(observed_counts.keys())
        observed = np.array([observed_counts[k] for k in labels], dtype=float)
        if isinstance(expected_ratios, Mapping):
            if set(expected_ratios) != set(labels):
                raise ValidationError(
                    f"Observed variants {sorted(labels)} do not match planned variants "
                    f"{sorted(expected_ratios)}"
                )
            expected_p = np.array([expected_ratios[k] for k in labels], dtype=float)
        else:
            expected_p = np.asarray(expected_ratios, dtype=float)
    else:
        observed = np.asarray(observed_counts, dtype=float)
        expected_p = np.asarray(
            list(expected_ratios.values())
            if isinstance(expected_ratios, Mapping)
            else expected_ratios,
            dtype=float,
        )
        labels = [str(i) for i in range(len(observed))]

    if expected_p.size != observed.size:
        raise ValidationError("expected ratios must have one entry per observed variant")
    if observed.size < 2:
        raise ValidationError("SRM requires at least two variants")
    if observed.sum() <= 0:
        raise ValidationError("observed counts must sum to a positive value")
    if np.any(expected_p < 0) or expected_p.sum() <= 0:
        raise ValidationError("expected ratios must be non-negative and sum to > 0")
    expected_p = expected_p / expected_p.sum()
    expected = expected_p * observed.sum()
    if np.any(expected < 5):
        warning = "Expected count below 5 in at least one arm; chi-square approximation is fragile."
    else:
        warning = None
    stat, p_value = chisquare(observed, expected)
    mismatch = bool(p_value < alpha)
    realized = (observed / observed.sum()).tolist()
    return {
        "labels": labels,
        "observed_counts": observed.astype(int).tolist(),
        "expected_counts": expected.tolist(),
        "observed_ratios": realized,
        "expected_ratios": expected_p.tolist(),
        "chi_square": float(stat),
        "p_value": float(p_value),
        "alpha": alpha,
        "srm_detected": mismatch,
        "warning": warning,
        "interpretation": (
            "Sample ratio mismatch detected. Randomization or logging is suspect."
            if mismatch
            else "Observed allocation is consistent with the planned ratios at the SRM threshold."
        ),
    }
