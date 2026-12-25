"""Guardrail evaluation from unit-level data.

Each guardrail is a pre-registered non-inferiority test:

- ``non_inferior``: the one-sided test rejects H0 "treatment is worse than
  control by at least ``margin``" at level ``alpha``.
- ``harm``: the whole ``1 - 2*alpha`` interval lies beyond ``-margin``, i.e.
  the data show a degradation larger than the tolerated margin.

Margins are absolute differences in the metric's own units. For metrics where
lower is better (latency, refund rate), set ``higher_is_better`` to False. Means are
then tested on ``-Y`` and rates on ``1 - Y`` (the rate of the event not happening),
which stays a rate. Both change the sign of the difference and nothing else, so the
estimate and the interval are turned back before they are reported.

When clusters were randomized (``cluster_col``), users of one cluster are not
independent. The test then uses the totals of each cluster and counts clusters.

Users without a value are left out and counted in ``n_missing_control`` and
``n_missing_treatment``. If they are more frequent in one arm the remaining users are no
longer comparable, and the guardrail counts as not evaluated.

Columns outside the standard schema are averaged per user (0/1 flags use the
maximum) unless the guardrail sets ``aggregation`` to ``mean``, ``sum`` or ``max``.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import fisher_exact

from experimentiq.exceptions import ExperimentIQError, ValidationError
from experimentiq.frequentist.equivalence import cluster_non_inferiority, non_inferiority
from experimentiq.frequentist.ratio import delta_method_ratio
from experimentiq.types import TestResult, as_bool

MISSINGNESS_ALPHA = 0.01


def _is_binary(values: np.ndarray) -> bool:
    observed = values[~np.isnan(values)]
    return observed.size > 0 and bool(np.all(np.isin(np.unique(observed), [0.0, 1.0])))


def _cluster_totals(
    arm: pd.DataFrame, cluster_col: str, values: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Total and number of the observed values in each cluster."""
    observed = pd.Series(values, index=arm.index).groupby(arm[cluster_col]).agg(["sum", "count"])
    observed = observed.loc[observed["count"] > 0]
    return observed["sum"].to_numpy(dtype=float), observed["count"].to_numpy(dtype=float)


def _missingness_p_value(
    control: pd.DataFrame, treatment: pd.DataFrame, metric: str, cluster_col: str | None
) -> float:
    """Test whether values are missing equally often in both arms."""
    gaps = [arm[metric].isna().to_numpy(dtype=float) for arm in (control, treatment)]
    if not any(g.any() for g in gaps):
        return 1.0
    if cluster_col is None:
        table = [[int(g.sum()), int(g.size - g.sum())] for g in gaps]
        return float(fisher_exact(table)[1])
    c = _cluster_totals(control, cluster_col, gaps[0])
    t = _cluster_totals(treatment, cluster_col, gaps[1])
    p_value = delta_method_ratio(*c, *t, clusters=True).p_value
    return 0.0 if p_value is None else float(p_value)


def evaluate_guardrails(
    units: pd.DataFrame,
    specs: list[dict[str, Any]],
    variant_col: str = "variant",
    control_label: str = "control",
    treatment_label: str = "treatment",
    alpha: float = 0.05,
    cluster_col: str | None = None,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for spec in specs:
        metric = spec.get("metric")
        if not metric or "margin" not in spec:
            raise ValidationError("each guardrail needs 'metric' and 'margin'")
        margin = float(spec["margin"])
        higher_is_better = as_bool(spec.get("higher_is_better"))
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
        control = units.loc[units[variant_col] == control_label]
        treatment = units.loc[units[variant_col] == treatment_label]
        c = control[metric].to_numpy(dtype=float)
        t = treatment[metric].to_numpy(dtype=float)
        base |= {
            "alpha": alpha,
            "unit": cluster_col or "user",
            "n_missing_control": int(np.isnan(c).sum()),
            "n_missing_treatment": int(np.isnan(t).sum()),
        }
        kind = spec.get("metric_type") or (
            "binary" if _is_binary(np.concatenate([c, t])) else "mean"
        )
        sign = 1.0 if higher_is_better else -1.0
        if higher_is_better:
            better_c, better_t = c, t
        elif kind == "binary":
            better_c, better_t = 1 - c, 1 - t
        else:
            better_c, better_t = -c, -t
        try:
            gap_p = _missingness_p_value(control, treatment, metric, cluster_col)
            test: TestResult
            if cluster_col is None:
                test = non_inferiority(better_c, better_t, margin=margin, alpha=alpha, metric=kind)
            else:
                if np.isinf(np.concatenate([c, t])).any():
                    raise ValidationError("the metric contains infinite values")
                test = cluster_non_inferiority(
                    *_cluster_totals(control, cluster_col, better_c),
                    *_cluster_totals(treatment, cluster_col, better_t),
                    margin=margin,
                    alpha=alpha,
                )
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
        if gap_p < MISSINGNESS_ALPHA:
            results[-1] |= {
                "error": f"'{metric}' is missing more often in one arm",
                "non_inferior": False,
                "harm": False,
            }
    return results
