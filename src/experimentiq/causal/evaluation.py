"""Uplift / Qini evaluation on an honest holdout set."""

from __future__ import annotations

from typing import Any

import numpy as np


def uplift_curve(
    y: np.ndarray, w: np.ndarray, cate: np.ndarray, n_bins: int = 10
) -> list[dict[str, float]]:
    order = np.argsort(-cate)
    y, w = y[order], w[order]
    rows = []
    n = len(y)
    for k in range(1, n_bins + 1):
        m = max(1, int(n * k / n_bins))
        yt, wt = y[:m], w[:m]
        treat = yt[wt == 1]
        ctrl = yt[wt == 0]
        uplift = float(treat.mean() - ctrl.mean()) if treat.size and ctrl.size else 0.0
        rows.append({"fraction": k / n_bins, "uplift": uplift, "n": m})
    return rows


def qini_curve(
    y: np.ndarray, w: np.ndarray, cate: np.ndarray, n_bins: int = 10
) -> list[dict[str, float]]:
    order = np.argsort(-cate)
    y, w = y[order], w[order]
    rows = []
    n = len(y)
    for k in range(1, n_bins + 1):
        m = max(1, int(n * k / n_bins))
        yt, wt = y[:m], w[:m]
        qini = float(
            yt[wt == 1].sum() - yt[wt == 0].sum() * ((wt == 1).sum() / max((wt == 0).sum(), 1))
        )
        rows.append(
            {
                "fraction": k / n_bins,
                "qini": qini,
                "n_t": int((wt == 1).sum()),
                "n_c": int((wt == 0).sum()),
            }
        )
    return rows


def auuc(curve: list[dict[str, float]], key: str = "uplift") -> float:
    xs = [0.0] + [row["fraction"] for row in curve]
    ys = [0.0] + [row[key] for row in curve]
    return float(np.trapezoid(ys, xs))


def policy_value(
    y: np.ndarray, w: np.ndarray, cate: np.ndarray, threshold: float = 0.0
) -> dict[str, Any]:
    """IPW policy value for treating units with CATE above threshold.

    Valid under randomized assignment with known propensity, here estimated
    by the sample treatment share.
    """
    e = float(w.mean())
    treat = cate > threshold
    # Inverse probability weighting of the observed outcome under the policy
    value = np.mean(np.where(treat, w * y / max(e, 1e-6), (1 - w) * y / max(1 - e, 1e-6)))
    treat_all = float(np.mean(w * y / max(e, 1e-6)))
    treat_none = float(np.mean((1 - w) * y / max(1 - e, 1e-6)))
    return {
        "policy_value": float(value),
        "treat_all_value": treat_all,
        "treat_none_value": treat_none,
        "share_treated_by_policy": float(treat.mean()),
        "threshold": threshold,
    }


def calibration_table(
    y: np.ndarray, w: np.ndarray, cate: np.ndarray, n_bins: int = 5
) -> list[dict[str, float]]:
    bins = np.quantile(cate, np.linspace(0, 1, n_bins + 1))
    rows = []
    for i in range(n_bins):
        mask = (cate >= bins[i]) & (cate <= bins[i + 1] if i == n_bins - 1 else cate < bins[i + 1])
        if mask.sum() < 4:
            continue
        yt, wt, ct = y[mask], w[mask], cate[mask]
        realized = (
            float(yt[wt == 1].mean() - yt[wt == 0].mean())
            if (wt == 1).any() and (wt == 0).any()
            else 0.0
        )
        rows.append(
            {
                "bin": i + 1,
                "predicted": float(ct.mean()),
                "realized": realized,
                "n": int(mask.sum()),
            }
        )
    return rows
