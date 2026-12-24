"""Guardrail evaluation from unit-level data.

Each guardrail is a pre-registered non-inferiority test:

- ``non_inferior``: the one-sided test rejects H0 "treatment is worse than
  control by at least ``margin``" at level ``alpha``.
- ``harm``: the whole ``1 - 2*alpha`` interval lies beyond ``-margin``, i.e.
  the data show a degradation larger than the tolerated margin.

Margins are absolute differences in the metric's own units. For metrics where
lower is better (latency, refund rate), set ``higher_is_better`` to False; the
test is run on the sign-flipped difference.

Columns outside the standard schema are averaged per user (0/1 flags use the
maximum) unless the guardrail sets ``aggregation`` to ``mean``, ``sum`` or ``max``.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from experimentiq.exceptions import ExperimentIQError, ValidationError
from experimentiq.frequentist.equivalence import non_inferiority


def _is_binary(values: np.ndarray) -> bool:
    observed = values[~np.isnan(values)]
    return observed.size > 0 and bool(np.all(np.isin(np.unique(observed), [0.0, 1.0])))


def evaluate_guardrails(
    units: pd.DataFrame,
    specs: list[dict[str, Any]],
    variant_col: str = "variant",
    control_label: str = "control",
    treatment_label: str = "treatment",
    alpha: float = 0.05,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for spec in specs:
        metric = spec.get("metric")
        if not metric or "margin" not in spec:
            raise ValidationError("each guardrail needs 'metric' and 'margin'")
        margin = float(spec["margin"])
        higher_is_better = bool(spec.get("higher_is_better", True))
        base = {"metric": metric, "margin": margin, "higher_is_better": higher_is_better}
        if metric not in units.columns:
            results.append(
                {
                    **base,
                    "error": f"column '{metric}' not found",
                    "non_inferior": False,
                    "harm": False,
                }
            )
            continue
        c = units.loc[units[variant_col] == control_label, metric].to_numpy(dtype=float)
        t = units.loc[units[variant_col] == treatment_label, metric].to_numpy(dtype=float)
        kind = spec.get("metric_type") or (
            "binary" if _is_binary(np.concatenate([c, t])) else "mean"
        )
        sign = 1.0 if higher_is_better else -1.0
        try:
            test = non_inferiority(sign * c, sign * t, margin=margin, alpha=alpha, metric=kind)
        except ExperimentIQError as exc:
            results.append({**base, "error": str(exc), "non_inferior": False, "harm": False})
            continue
        assert test.ci is not None
        oriented_high = test.ci.high
        low, high = sorted((sign * test.ci.low, sign * test.ci.high))
        results.append(
            {
                **base,
                "metric_type": kind,
                "estimate": sign * test.estimate,
                "ci": {"low": low, "high": high, "level": test.ci.level},
                "p_value": test.p_value,
                "non_inferior": bool(test.extras["non_inferior"]),
                "harm": bool(oriented_high < -margin),
                "n_control": test.n_control,
                "n_treatment": test.n_treatment,
            }
        )
    return results
