"""Numbers behind the reports on the two larger public datasets.

``experimentiq case-study upworthy`` and ``experimentiq case-study online-retail``
write these dictionaries to ``reports/``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from experimentiq.datasets.online_retail import assign_arms, customer_outcomes, load_transactions
from experimentiq.datasets.upworthy import (
    audit_upworthy,
    identical_pairs,
    load_packages,
    prepare_upworthy,
)
from experimentiq.exceptions import ValidationError
from experimentiq.pipeline import analyze_experiment
from experimentiq.variance_reduction.cuped import cuped_adjust


def _rate(flags: pd.Series | np.ndarray) -> dict[str, float | int]:
    values = np.asarray(flags, dtype=float)
    share = float(values.mean())
    return {
        "n": int(values.size),
        "count": int(values.sum()),
        "share": share,
        "standard_error": float(np.sqrt(share * (1 - share) / values.size)),
    }


def _largest(tests: pd.DataFrame) -> str:
    return str(tests["test_id"].to_numpy()[tests["viewers"].to_numpy().argmax()])


def _analyze_test(packages: pd.DataFrame, test_id: str) -> dict[str, Any]:
    """Run one archive test through the same pipeline as an upload."""
    frame = prepare_upworthy(packages, test_id)
    test = packages.loc[packages["clickability_test_id"] == test_id]
    arms = [str(v) for v in test["variant"]]
    result = analyze_experiment(
        frame,
        experiment={
            "primary_metric": "clicked",
            "control_label": arms[0],
            "treatment_labels": arms[1:],
        },
    )
    family = (result["analysis"] or {}).get("multiple_testing")
    adjusted = {r["label"]: r["p_adjusted"] for r in family["results"]} if family else {}
    return {
        "test_id": test_id,
        "decision": result["decision"]["label"],
        "reason_codes": result["decision"]["reason_codes"],
        "packages": [
            {
                "variant": row["variant"],
                "headline": row["headline"],
                "viewers": int(row["impressions"]),
                "clicks": int(row["clicks"]),
                "holm_p_value": adjusted.get(row["variant"]),
            }
            for _, row in test.iterrows()
        ],
    }


def upworthy_case_study(raw: pd.DataFrame | str | Path) -> dict[str, Any]:
    """Audit every test, then run two of them through the full pipeline.

    The two examples are picked by size, not by result: the largest headline-only
    test after the reported problem period, and the largest test inside it.
    """
    packages = load_packages(raw)
    audit = audit_upworthy(packages)
    periods: dict[str, Any] = {}
    for period in ("before", "reported_problem", "after"):
        tests = audit.loc[audit["period"] == period]
        if tests.empty:
            raise ValidationError(f"the file has no tests from the period '{period}'")
        periods[period] = {
            "first_test": str(tests["started_at"].min().date()),
            "last_test": str(tests["started_at"].max().date()),
            "srm_detected": _rate(tests["srm_detected"]),
        }
    months = audit.groupby(audit["started_at"].dt.strftime("%Y-%m"))["srm_detected"]
    usable = audit.loc[(audit["period"] == "after") & ~audit["srm_detected"]]
    headline_only = usable.loc[usable["same_image"] & usable["distinct_headlines"]]
    if headline_only.empty:
        raise ValidationError("the file has no usable headline-only test")
    broken = audit.loc[audit["period"] == "reported_problem"]
    return {
        "tests": int(len(audit)),
        "packages": int(len(packages)),
        "viewers": int(packages["impressions"].sum()),
        "clicks": int(packages["clicks"].sum()),
        "srm_by_period": periods,
        "srm_by_month": {str(m): _rate(flags) for m, flags in months},
        "usable_tests": {
            "median_viewers": float(usable["viewers"].median()),
            "median_click_rate": float(usable["click_rate"].median()),
            "any_difference": _rate(usable["any_difference"]),
            "headline_only_any_difference": _rate(headline_only["any_difference"]),
        },
        "identical_pairs": identical_pairs(packages),
        "examples": {
            "largest_headline_only_test": _analyze_test(packages, _largest(headline_only)),
            "largest_test_in_problem_period": _analyze_test(packages, _largest(broken)),
        },
    }


def _repeat_splits(
    customers: pd.DataFrame, *, lift: float, n_splits: int, seed: int, alpha: float = 0.05
) -> dict[str, Any]:
    """Split the same customers many times and compare the results with the truth."""
    truth = lift * float(customers["revenue"].mean())
    rows = []
    for i in range(n_splits):
        adjusted = cuped_adjust(
            assign_arms(customers, seed=seed + i, lift=lift), "revenue", "pre_experiment_revenue"
        )
        row: dict[str, float] = {"variance_reduction": adjusted["variance_reduction"]}
        for name, key in (("welch", "raw"), ("cuped", "adjusted")):
            test = adjusted[key]
            row[f"{name}_estimate"] = test["estimate"]
            row[f"{name}_reject"] = test["p_value"] < alpha
            row[f"{name}_cover"] = test["ci"]["low"] <= truth <= test["ci"]["high"]
            row[f"{name}_width"] = test["ci"]["high"] - test["ci"]["low"]
        rows.append(row)
    runs = pd.DataFrame(rows)
    out: dict[str, Any] = {
        "lift": lift,
        "true_effect": truth,
        "n_splits": n_splits,
        "median_variance_reduction": float(runs["variance_reduction"].median()),
    }
    for name in ("welch", "cuped"):
        out[name] = {
            "significant": _rate(runs[f"{name}_reject"]),
            "coverage": _rate(runs[f"{name}_cover"]),
            "mean_estimate": float(runs[f"{name}_estimate"].mean()),
            "median_interval_width": float(runs[f"{name}_width"].median()),
        }
    return out


def online_retail_case_study(
    raw: Any, *, n_splits: int = 5000, lift: float = 0.20, seed: int = 42
) -> dict[str, Any]:
    """A/A tests and tests with a known simulated lift on real customers."""
    customers = customer_outcomes(load_transactions(raw))
    revenue = customers["revenue"]
    top = max(1, round(len(customers) * 0.01))
    return {
        "seed": seed,
        "customers": {
            "n": int(len(customers)),
            "purchased": float(customers["purchased"].mean()),
            "mean_revenue": float(revenue.mean()),
            "median_revenue": float(revenue.median()),
            "sd_revenue": float(revenue.std()),
            "max_revenue": float(revenue.max()),
            "share_of_revenue_from_top_1_percent": float(
                revenue.nlargest(top).sum() / revenue.sum()
            ),
            "correlation_with_pre_period": float(revenue.corr(customers["pre_experiment_revenue"])),
        },
        "no_effect": _repeat_splits(customers, lift=0.0, n_splits=n_splits, seed=seed),
        "simulated_lift": _repeat_splits(customers, lift=lift, n_splits=n_splits, seed=seed),
    }
