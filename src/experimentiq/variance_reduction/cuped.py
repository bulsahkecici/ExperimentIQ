"""CUPED: Controlled-experiment Using Pre-Experiment Data.

Y_adj = Y - theta * (X - E[X])
theta = Cov(Y, X) / Var(X)

X must be pre-treatment. Using a post-treatment covariate can bias the
treatment effect.

Reference: Deng, Xu, Kohavi, Walker, WSDM 2013.
DOI: 10.1145/2433396.2433413
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from experimentiq.exceptions import ValidationError
from experimentiq.frequentist.continuous import welch_ttest


def cuped_theta(y: np.ndarray, x: np.ndarray) -> float:
    y = np.asarray(y, dtype=float)
    x = np.asarray(x, dtype=float)
    if y.size != x.size:
        raise ValidationError("Y and X must align")
    var_x = float(np.var(x, ddof=1))
    if var_x == 0:
        return 0.0
    return float(np.cov(y, x, ddof=1)[0, 1] / var_x)


def cuped_adjust(
    frame: pd.DataFrame,
    outcome: str,
    covariate: str,
    variant_col: str = "variant",
    control_label: str = "control",
    treatment_label: str = "treatment",
    cross_fit: bool = True,
    n_folds: int = 2,
    seed: int = 42,
) -> dict[str, Any]:
    if covariate.startswith("post_") or covariate in {outcome, "converted", "revenue"}:
        raise ValidationError(
            "CUPED covariate must be pre-treatment. Post-treatment variables are rejected."
        )
    data = frame[[variant_col, outcome, covariate]].dropna().copy()
    y = data[outcome].to_numpy(float)
    x = data[covariate].to_numpy(float)
    if cross_fit:
        rng = np.random.default_rng(seed)
        folds = rng.integers(0, n_folds, size=len(data))
        adjusted = np.empty(len(data))
        thetas = []
        for fold in range(n_folds):
            train = folds != fold
            test = folds == fold
            theta = cuped_theta(y[train], x[train])
            thetas.append(theta)
            adjusted[test] = y[test] - theta * (x[test] - x[train].mean())
        theta = float(np.mean(thetas))
    else:
        theta = cuped_theta(y, x)
        adjusted = y - theta * (x - x.mean())
    data["y_adj"] = adjusted
    # A covariate that treatment can move is not pre-treatment. The engine
    # cannot see when a column was measured, but a strong difference between
    # arms is the signature of a post-treatment covariate (or broken
    # randomization), so it is reported and flagged.
    cov_c = data.loc[data[variant_col] == control_label, covariate].to_numpy(float)
    cov_t = data.loc[data[variant_col] == treatment_label, covariate].to_numpy(float)
    balance_p = None
    if cov_c.size >= 2 and cov_t.size >= 2 and (np.var(cov_c) > 0 or np.var(cov_t) > 0):
        balance_p = float(welch_ttest(cov_c, cov_t).p_value or 1.0)
    balance_warning = None
    if balance_p is not None and balance_p < 0.001:
        balance_warning = (
            f"Covariate '{covariate}' differs between arms (p = {balance_p:.2g}). It may be "
            "post-treatment or randomization may be broken; do not rely on the CUPED estimate."
        )
    raw_c = data.loc[data[variant_col] == control_label, outcome].to_numpy()
    raw_t = data.loc[data[variant_col] == treatment_label, outcome].to_numpy()
    adj_c = data.loc[data[variant_col] == control_label, "y_adj"].to_numpy()
    adj_t = data.loc[data[variant_col] == treatment_label, "y_adj"].to_numpy()
    raw = welch_ttest(raw_c, raw_t)
    adj = welch_ttest(adj_c, adj_t)
    var_raw = float(np.var(y, ddof=1))
    var_adj = float(np.var(adjusted, ddof=1))
    reduction = 0.0 if var_raw == 0 else 1 - var_adj / var_raw
    n_eff_ratio = 1.0 if var_adj == 0 else var_raw / var_adj
    corr = float(np.corrcoef(y, x)[0, 1]) if np.std(x) > 0 and np.std(y) > 0 else 0.0
    return {
        "theta": theta,
        "correlation": corr,
        "variance_raw": var_raw,
        "variance_adjusted": var_adj,
        "variance_reduction": float(reduction),
        "effective_sample_size_ratio": float(n_eff_ratio),
        "cross_fit": cross_fit,
        "raw": raw.to_dict(),
        "adjusted": adj.to_dict(),
        "n": int(len(data)),
        "covariate_balance_p_value": balance_p,
        "warning": balance_warning,
    }
