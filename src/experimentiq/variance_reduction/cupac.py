"""CUPAC-style ML adjustment with cross-fitting.

A model predicts the outcome from pre-treatment features. The residual
Y - m(X) is then compared across arms. Cross-fitting avoids using the
same rows to train and evaluate the adjustment.

The model here is a small gradient-boosting regressor. Swapping in another
model needs its own Type I error check.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.model_selection import KFold

from experimentiq.exceptions import ValidationError
from experimentiq.frequentist.continuous import welch_ttest


def cupac_adjust(
    frame: pd.DataFrame,
    outcome: str,
    features: list[str],
    variant_col: str = "variant",
    control_label: str = "control",
    treatment_label: str = "treatment",
    n_folds: int = 5,
    seed: int = 42,
) -> dict[str, Any]:
    if not features:
        raise ValidationError("CUPAC requires at least one pre-treatment feature")
    for feature in features:
        if feature.startswith("post_") or feature == outcome:
            raise ValidationError("CUPAC features must be pre-treatment.")
    data = frame[[variant_col, outcome, *features]].dropna().copy()
    x = data[features].to_numpy(float)
    y = data[outcome].to_numpy(float)
    preds = np.empty(len(data))
    splitter = KFold(n_splits=min(n_folds, len(data)), shuffle=True, random_state=seed)
    for train, test in splitter.split(x):
        model = GradientBoostingRegressor(random_state=seed, max_depth=2, n_estimators=50)
        model.fit(x[train], y[train])
        preds[test] = model.predict(x[test])
    residual = y - preds
    data["residual"] = residual
    raw = welch_ttest(
        data.loc[data[variant_col] == control_label, outcome].to_numpy(),
        data.loc[data[variant_col] == treatment_label, outcome].to_numpy(),
    )
    adj = welch_ttest(
        data.loc[data[variant_col] == control_label, "residual"].to_numpy(),
        data.loc[data[variant_col] == treatment_label, "residual"].to_numpy(),
    )
    var_raw = float(np.var(y, ddof=1))
    var_adj = float(np.var(residual, ddof=1))
    return {
        "method": "cupac_cross_fit",
        "features": features,
        "variance_reduction": 0.0 if var_raw == 0 else float(1 - var_adj / var_raw),
        "raw": raw.to_dict(),
        "adjusted": adj.to_dict(),
        "n": int(len(data)),
        "n_folds": n_folds,
        "seed": seed,
    }
