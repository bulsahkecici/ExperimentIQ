"""Effect-size estimators."""

from __future__ import annotations

import numpy as np


def lift(control_mean: float, treatment_mean: float) -> dict[str, float | None]:
    absolute = treatment_mean - control_mean
    relative = None if control_mean == 0 else absolute / control_mean
    return {
        "absolute_lift": float(absolute),
        "relative_lift": None if relative is None else float(relative),
    }


def cohens_d(control: np.ndarray, treatment: np.ndarray) -> float:
    c = np.asarray(control, dtype=float)
    t = np.asarray(treatment, dtype=float)
    n_c, n_t = c.size, t.size
    if n_c < 2 or n_t < 2:
        return float("nan")
    pooled = np.sqrt(((n_c - 1) * c.var(ddof=1) + (n_t - 1) * t.var(ddof=1)) / (n_c + n_t - 2))
    if pooled == 0:
        return 0.0 if t.mean() == c.mean() else float("inf") * np.sign(t.mean() - c.mean())
    return float((t.mean() - c.mean()) / pooled)


def hedges_g(control: np.ndarray, treatment: np.ndarray) -> float:
    d = cohens_d(control, treatment)
    n = np.asarray(control).size + np.asarray(treatment).size
    if n <= 3 or not np.isfinite(d):
        return d
    correction = 1 - 3 / (4 * n - 9)
    return float(d * correction)
