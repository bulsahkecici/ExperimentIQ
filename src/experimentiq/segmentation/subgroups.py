"""Segment treatment-effect estimates.

Pre-specified segments can be confirmatory if they were registered.
All other segment scans are exploratory and are labeled as such.
The module never reports only the significant segments.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from experimentiq.frequentist.continuous import welch_ttest
from experimentiq.frequentist.proportions import two_proportion_ztest
from experimentiq.multiple_testing.corrections import benjamini_hochberg, holm


def segment_effects(
    frame: pd.DataFrame,
    segment_col: str,
    metric_col: str,
    variant_col: str = "variant",
    control_label: str = "control",
    treatment_label: str = "treatment",
    metric_type: str = "binary",
    prespecified: list[str] | None = None,
    alpha: float = 0.05,
) -> dict[str, Any]:
    rows = []
    for segment, group in frame.groupby(segment_col):
        c = group.loc[group[variant_col] == control_label, metric_col].to_numpy()
        t = group.loc[group[variant_col] == treatment_label, metric_col].to_numpy()
        if len(c) < 2 or len(t) < 2:
            continue
        result = two_proportion_ztest(c, t) if metric_type == "binary" else welch_ttest(c, t)
        rows.append(
            {
                "segment": str(segment),
                "n_control": result.n_control,
                "n_treatment": result.n_treatment,
                "estimate": result.estimate,
                "p_value": result.p_value,
                "ci": None if result.ci is None else result.ci.to_dict(),
                "prespecified": bool(prespecified and str(segment) in prespecified),
            }
        )
    labels = [str(r["segment"]) for r in rows]
    p_values = [1.0 if r["p_value"] is None else float(r["p_value"]) for r in rows]  # type: ignore[arg-type]
    holm_res = holm(p_values, alpha=alpha, labels=labels) if rows else {"results": []}
    bh_res = benjamini_hochberg(p_values, alpha=alpha, labels=labels) if rows else {"results": []}
    holm_map = {r["label"]: r for r in holm_res["results"]}
    bh_map = {r["label"]: r for r in bh_res["results"]}
    for row in rows:
        row["holm"] = holm_map.get(row["segment"])
        row["bh"] = bh_map.get(row["segment"])
        row["claim_type"] = "confirmatory" if row["prespecified"] else "exploratory"
    return {
        "segment_col": segment_col,
        "n_segments": len(rows),
        "results": rows,
        "note": (
            "All evaluated segments are returned. Exploratory segment findings "
            "are not confirmatory experiment results."
        ),
    }
