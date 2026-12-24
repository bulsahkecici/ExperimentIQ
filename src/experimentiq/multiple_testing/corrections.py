"""Family-wise and FDR corrections.

FWER is the probability of at least one false rejection in the family.
FDR is the expected proportion of false discoveries among rejections.

Primary confirmatory tests and exploratory tests must be declared as
separate families. Scanning many segments and reporting only significant
ones is not a valid confirmatory analysis.

References
----------
- Bonferroni, 1936.
- Holm, 1979, Scandinavian Journal of Statistics.
- Benjamini and Hochberg, 1995, JRSS-B.
"""

from __future__ import annotations

from typing import Any

import numpy as np


def _as_arrays(p_values: list[float], labels: list[str] | None) -> tuple[np.ndarray, list[str]]:
    p = np.asarray(p_values, dtype=float)
    if labels is None:
        labels = [f"H{i + 1}" for i in range(len(p))]
    if len(labels) != len(p):
        raise ValueError("labels must match p-values")
    return p, labels


def bonferroni(
    p_values: list[float], alpha: float = 0.05, labels: list[str] | None = None
) -> dict[str, Any]:
    p, labels = _as_arrays(p_values, labels)
    m = len(p)
    adjusted = np.minimum(p * m, 1.0)
    return {
        "method": "bonferroni",
        "error_rate": "FWER",
        "alpha": alpha,
        "family_size": m,
        "results": [
            {
                "label": labels[i],
                "p_value": float(p[i]),
                "p_adjusted": float(adjusted[i]),
                "reject": bool(adjusted[i] <= alpha),
            }
            for i in range(m)
        ],
    }


def holm(
    p_values: list[float], alpha: float = 0.05, labels: list[str] | None = None
) -> dict[str, Any]:
    p, labels = _as_arrays(p_values, labels)
    m = len(p)
    order = np.argsort(p)
    adjusted = np.empty(m)
    running = 0.0
    for rank, idx in enumerate(order):
        value = (m - rank) * p[idx]
        running = max(running, value)
        adjusted[idx] = min(running, 1.0)
    # Holm reject sequentially
    reject = np.zeros(m, dtype=bool)
    for rank, idx in enumerate(order):
        if p[idx] <= alpha / (m - rank):
            reject[idx] = True
        else:
            break
    return {
        "method": "holm",
        "error_rate": "FWER",
        "alpha": alpha,
        "family_size": m,
        "results": [
            {
                "label": labels[i],
                "p_value": float(p[i]),
                "p_adjusted": float(adjusted[i]),
                "reject": bool(reject[i]),
            }
            for i in range(m)
        ],
    }


def benjamini_hochberg(
    p_values: list[float], alpha: float = 0.05, labels: list[str] | None = None
) -> dict[str, Any]:
    p, labels = _as_arrays(p_values, labels)
    m = len(p)
    order = np.argsort(p)
    adjusted = np.empty(m)
    prev = 1.0
    for rank in range(m, 0, -1):
        idx = order[rank - 1]
        value = p[idx] * m / rank
        prev = min(prev, value)
        adjusted[idx] = min(prev, 1.0)
    thresh = None
    reject = np.zeros(m, dtype=bool)
    for rank in range(m, 0, -1):
        idx = order[rank - 1]
        if p[idx] <= alpha * rank / m:
            thresh = rank
            break
    if thresh is not None:
        reject[order[:thresh]] = True
    return {
        "method": "benjamini_hochberg",
        "error_rate": "FDR",
        "alpha": alpha,
        "family_size": m,
        "results": [
            {
                "label": labels[i],
                "p_value": float(p[i]),
                "p_adjusted": float(adjusted[i]),
                "reject": bool(reject[i]),
            }
            for i in range(m)
        ],
    }


def hierarchical_testing(
    primary: dict[str, float],
    secondary: dict[str, float],
    alpha: float = 0.05,
) -> dict[str, Any]:
    """Gate secondary tests on primary success. Secondary family uses Holm."""
    primary_pass = {k: v <= alpha for k, v in primary.items()}
    gate_open = all(primary_pass.values()) if primary_pass else False
    secondary_result = holm(list(secondary.values()), alpha=alpha, labels=list(secondary.keys()))
    if not gate_open:
        for row in secondary_result["results"]:
            row["reject"] = False
            row["gated"] = True
    return {
        "method": "hierarchical",
        "primary": primary_pass,
        "gate_open": gate_open,
        "secondary": secondary_result,
        "note": "Secondary claims are confirmatory only if the primary gate is open.",
    }
