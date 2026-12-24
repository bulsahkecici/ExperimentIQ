"""Bootstrap confidence intervals that preserve the randomization unit."""

from __future__ import annotations

import numpy as np
import pandas as pd

from experimentiq.exceptions import InsufficientDataError
from experimentiq.types import Interval


def bootstrap_ci(
    control: np.ndarray,
    treatment: np.ndarray,
    n_boot: int = 2000,
    alpha: float = 0.05,
    seed: int = 42,
    statistic: str = "mean_diff",
) -> dict:
    c = np.asarray(control, dtype=float)
    t = np.asarray(treatment, dtype=float)
    c, t = c[~np.isnan(c)], t[~np.isnan(t)]
    if c.size == 0 or t.size == 0:
        raise InsufficientDataError("empty sample")
    rng = np.random.default_rng(seed)
    draws = np.empty(n_boot)
    for i in range(n_boot):
        c_s = rng.choice(c, size=c.size, replace=True)
        t_s = rng.choice(t, size=t.size, replace=True)
        draws[i] = (
            (t_s.mean() - c_s.mean())
            if statistic == "mean_diff"
            else (np.median(t_s) - np.median(c_s))
        )
    low, high = np.quantile(draws, [alpha / 2, 1 - alpha / 2])
    estimate = float(
        (t.mean() - c.mean()) if statistic == "mean_diff" else (np.median(t) - np.median(c))
    )
    return {
        "estimate": estimate,
        "ci": Interval(float(low), float(high), 1 - alpha, "percentile_bootstrap").to_dict(),
        "n_boot": n_boot,
        "seed": seed,
        "unit": "observation",
    }


def cluster_bootstrap_ci(
    frame: pd.DataFrame,
    cluster_col: str,
    variant_col: str,
    metric_col: str,
    control_label: str,
    treatment_label: str,
    n_boot: int = 1000,
    alpha: float = 0.05,
    seed: int = 42,
) -> dict:
    """Resample clusters, not rows, then recompute the mean difference."""
    rng = np.random.default_rng(seed)
    clusters = frame[cluster_col].drop_duplicates().to_numpy()
    if clusters.size < 2:
        raise InsufficientDataError("cluster bootstrap requires at least two clusters")
    grouped = {cid: g for cid, g in frame.groupby(cluster_col)}
    draws = []
    for _ in range(n_boot):
        sampled = rng.choice(clusters, size=clusters.size, replace=True)
        boot = pd.concat([grouped[cid] for cid in sampled], ignore_index=True)
        c = boot.loc[boot[variant_col] == control_label, metric_col]
        t = boot.loc[boot[variant_col] == treatment_label, metric_col]
        if len(c) == 0 or len(t) == 0:
            continue
        draws.append(float(t.mean() - c.mean()))
    if not draws:
        raise InsufficientDataError("cluster bootstrap produced no valid replicates")
    low, high = np.quantile(draws, [alpha / 2, 1 - alpha / 2])
    c = frame.loc[frame[variant_col] == control_label, metric_col]
    t = frame.loc[frame[variant_col] == treatment_label, metric_col]
    return {
        "estimate": float(t.mean() - c.mean()),
        "ci": Interval(float(low), float(high), 1 - alpha, "cluster_bootstrap").to_dict(),
        "n_boot": n_boot,
        "n_clusters": int(clusters.size),
        "seed": seed,
        "unit": cluster_col,
    }
