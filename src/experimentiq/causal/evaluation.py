"""Uplift, Qini, policy and calibration on an honest holdout set.

Every estimate compares treated with control units, so a group that holds only one arm
has no estimate: its value is ``None``, not zero. Intervals are 95% normal intervals for
the holdout data given the scores; they do not include the uncertainty of the model fit.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from experimentiq.data_quality.covariates import check_propensity
from experimentiq.exceptions import ValidationError

Z_95 = 1.959963984540054


def _interval(estimate: float | None, se: float | None) -> dict[str, float | None]:
    if estimate is None or se is None:
        return {"se": None, "ci_low": None, "ci_high": None}
    return {"se": se, "ci_low": estimate - Z_95 * se, "ci_high": estimate + Z_95 * se}


def _difference(y: np.ndarray, w: np.ndarray) -> tuple[float | None, float | None]:
    """Difference in means and its standard error; None when it is not defined."""
    treated, control = y[w == 1], y[w == 0]
    if not treated.size or not control.size:
        return None, None
    estimate = float(treated.mean() - control.mean())
    if min(treated.size, control.size) < 2:
        return estimate, None
    variance = treated.var(ddof=1) / treated.size + control.var(ddof=1) / control.size
    return estimate, float(np.sqrt(variance))


def uplift_curve(
    y: np.ndarray, w: np.ndarray, cate: np.ndarray, n_bins: int = 10
) -> list[dict[str, Any]]:
    """Effect among the units with the highest scores, for growing shares of the sample."""
    order = np.argsort(-cate)
    y, w = y[order], w[order]
    rows = []
    n = len(y)
    for k in range(1, n_bins + 1):
        m = max(1, int(n * k / n_bins))
        estimate, se = _difference(y[:m], w[:m])
        rows.append(
            {
                "fraction": k / n_bins,
                "uplift": estimate,
                "n": m,
                "n_t": int((w[:m] == 1).sum()),
                "n_c": int((w[:m] == 0).sum()),
                **_interval(estimate, se),
            }
        )
    return rows


def qini_curve(
    y: np.ndarray, w: np.ndarray, cate: np.ndarray, n_bins: int = 10
) -> list[dict[str, Any]]:
    order = np.argsort(-cate)
    y, w = y[order], w[order]
    rows = []
    n = len(y)
    for k in range(1, n_bins + 1):
        m = max(1, int(n * k / n_bins))
        yt, wt = y[:m], w[:m]
        n_t, n_c = int((wt == 1).sum()), int((wt == 0).sum())
        gain = float(yt[wt == 1].sum() - yt[wt == 0].sum() * n_t / n_c) if n_t and n_c else None
        rows.append({"fraction": k / n_bins, "qini": gain, "n_t": n_t, "n_c": n_c})
    return rows


def auuc(curve: list[dict[str, Any]], key: str = "uplift") -> float | None:
    """Area under the curve, or None when a point of the curve is not defined."""
    if any(row[key] is None for row in curve):
        return None
    xs = [0.0] + [row["fraction"] for row in curve]
    ys = [0.0] + [row[key] for row in curve]
    return float(np.trapezoid(ys, xs))


def policy_value(
    y: np.ndarray,
    w: np.ndarray,
    cate: np.ndarray,
    threshold: float = 0.0,
    propensity: float | None = None,
) -> dict[str, Any]:
    """Inverse-probability value of treating the units with a score above ``threshold``.

    ``propensity`` is the assignment probability of the design. Without it the treated
    share of the sample is used, which is valid only for randomized assignment.
    """
    check_propensity(propensity)
    if not (w == 1).any() or not (w == 0).any():
        raise ValidationError("the policy value needs both arms in the evaluation data")
    e = float(w.mean()) if propensity is None else float(propensity)
    treat = cate > threshold
    if_treated, if_control = w * y / e, (1 - w) * y / (1 - e)
    under_policy = np.where(treat, if_treated, if_control)

    def _gain(reference: np.ndarray) -> dict[str, float | None]:
        difference = under_policy - reference
        estimate = float(difference.mean())
        se = float(difference.std(ddof=1) / np.sqrt(difference.size))
        return {"estimate": estimate, **_interval(estimate, se)}

    value = float(under_policy.mean())
    return {
        "policy_value": value,
        **_interval(value, float(under_policy.std(ddof=1) / np.sqrt(under_policy.size))),
        "treat_all_value": float(if_treated.mean()),
        "treat_none_value": float(if_control.mean()),
        "gain_over_treat_all": _gain(if_treated),
        "gain_over_treat_none": _gain(if_control),
        "share_treated_by_policy": float(treat.mean()),
        "threshold": threshold,
        "propensity": {"source": "sample share" if propensity is None else "known", "value": e},
    }


def calibration_table(
    y: np.ndarray, w: np.ndarray, cate: np.ndarray, n_bins: int = 5
) -> list[dict[str, Any]]:
    """Predicted and observed effect in groups of similar scores."""
    bins = np.quantile(cate, np.linspace(0, 1, n_bins + 1))
    rows = []
    for i in range(n_bins):
        mask = (cate >= bins[i]) & (cate <= bins[i + 1] if i == n_bins - 1 else cate < bins[i + 1])
        if not mask.any():  # tied scores can leave a group empty
            continue
        estimate, se = _difference(y[mask], w[mask])
        rows.append(
            {
                "bin": i + 1,
                "predicted": float(cate[mask].mean()),
                "realized": estimate,
                "n": int(mask.sum()),
                "n_t": int((w[mask] == 1).sum()),
                "n_c": int((w[mask] == 0).sum()),
                **_interval(estimate, se),
            }
        )
    return rows
