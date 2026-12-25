"""Regression adjustment and stratified estimation."""

from __future__ import annotations

import re
from typing import Any

import pandas as pd
import statsmodels.formula.api as smf

from experimentiq.data_quality.covariates import check_covariates
from experimentiq.exceptions import ValidationError

_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def regression_adjust(
    frame: pd.DataFrame,
    outcome: str,
    covariates: list[str],
    variant_col: str = "variant",
    treatment_label: str = "treatment",
    control_label: str = "control",
) -> dict[str, Any]:
    # Column names are interpolated into a patsy formula, which evaluates
    # Python expressions. Only plain identifiers are accepted.
    for name in [outcome, *covariates]:
        if not _IDENTIFIER.fullmatch(name):
            raise ValidationError(f"Column name {name!r} must be a plain identifier")
    missing = [c for c in [outcome, variant_col, *covariates] if c not in frame.columns]
    if missing:
        raise ValidationError(f"Missing columns: {missing}")
    # Only the two compared arms enter the model; other arms are not "control".
    data = frame.loc[frame[variant_col].isin([control_label, treatment_label])].copy()
    if data[variant_col].nunique() < 2:
        raise ValidationError("both control and treatment rows are required")
    if covariates:
        check_covariates(data, covariates, outcome=outcome, arm_col=variant_col)
    data["_treat"] = (data[variant_col] == treatment_label).astype(int)
    rhs = " + ".join(["_treat", *covariates]) if covariates else "_treat"
    model = smf.ols(f"{outcome} ~ {rhs}", data=data).fit(cov_type="HC1")
    effect = float(model.params["_treat"])
    ci = model.conf_int().loc["_treat"].tolist()
    return {
        "method": "ols_hc1",
        "estimate": effect,
        "std_error": float(model.bse["_treat"]),
        "p_value": float(model.pvalues["_treat"]),
        "ci": [float(ci[0]), float(ci[1])],
        "n": int(model.nobs),
        "r_squared": float(model.rsquared),
        "covariates": covariates,
    }


def stratified_estimate(
    frame: pd.DataFrame,
    outcome: str,
    stratum_col: str,
    variant_col: str = "variant",
    control_label: str = "control",
    treatment_label: str = "treatment",
) -> dict[str, Any]:
    rows = []
    weighted = 0.0
    total_n = 0
    for stratum, group in frame.groupby(stratum_col):
        c = group.loc[group[variant_col] == control_label, outcome]
        t = group.loc[group[variant_col] == treatment_label, outcome]
        if len(c) == 0 or len(t) == 0:
            continue
        effect = float(t.mean() - c.mean())
        n = int(len(group))
        rows.append({"stratum": str(stratum), "n": n, "effect": effect})
        weighted += effect * n
        total_n += n
    estimate = weighted / total_n if total_n else float("nan")
    return {"method": "stratified_difference", "estimate": estimate, "strata": rows, "n": total_n}
