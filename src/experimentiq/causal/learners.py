"""Meta-learners for CATE.

Individual treatment effects are not observed: each unit is seen under only
one treatment. CATE models estimate conditional averages, not realized
individual causal effects.

Randomized experiments identify ATE by design. Observational use of these
learners additionally requires unconfoundedness and overlap.

Post-treatment features must not enter the covariate matrix.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.model_selection import KFold

from experimentiq.exceptions import ValidationError


def _check_features(features: list[str]) -> None:
    for feature in features:
        if feature.startswith("post_"):
            raise ValidationError("Post-treatment features cannot be used for CATE.")


def _base_model(seed: int) -> GradientBoostingRegressor:
    return GradientBoostingRegressor(random_state=seed, max_depth=2, n_estimators=60)


def estimate_cate(
    frame: pd.DataFrame,
    outcome: str,
    treatment_col: str,
    features: list[str],
    method: str = "t_learner",
    seed: int = 42,
    test_size: float = 0.3,
) -> dict[str, Any]:
    _check_features(features)
    data = frame[[outcome, treatment_col, *features]].dropna().copy()
    rng = np.random.default_rng(seed)
    mask = rng.random(len(data)) >= test_size
    train, test = data.loc[mask], data.loc[~mask]
    if train[treatment_col].nunique() < 2 or test.empty:
        raise ValidationError("Honest split requires both arms in train and a non-empty test set")

    x_train = train[features].to_numpy(float)
    y_train = train[outcome].to_numpy(float)
    w_train = train[treatment_col].to_numpy(int)
    x_test = test[features].to_numpy(float)

    if method == "s_learner":
        model = _base_model(seed)
        model.fit(np.column_stack([x_train, w_train]), y_train)
        cate = model.predict(np.column_stack([x_test, np.ones(len(x_test))])) - model.predict(
            np.column_stack([x_test, np.zeros(len(x_test))])
        )
    elif method == "t_learner":
        m1, m0 = _base_model(seed), _base_model(seed + 1)
        m1.fit(x_train[w_train == 1], y_train[w_train == 1])
        m0.fit(x_train[w_train == 0], y_train[w_train == 0])
        cate = m1.predict(x_test) - m0.predict(x_test)
    elif method == "x_learner":
        m1, m0 = _base_model(seed), _base_model(seed + 1)
        m1.fit(x_train[w_train == 1], y_train[w_train == 1])
        m0.fit(x_train[w_train == 0], y_train[w_train == 0])
        d1 = y_train[w_train == 1] - m0.predict(x_train[w_train == 1])
        d0 = m1.predict(x_train[w_train == 0]) - y_train[w_train == 0]
        tau1, tau0 = _base_model(seed + 2), _base_model(seed + 3)
        tau1.fit(x_train[w_train == 1], d1)
        tau0.fit(x_train[w_train == 0], d0)
        prop = float(w_train.mean())
        cate = prop * tau0.predict(x_test) + (1 - prop) * tau1.predict(x_test)
    elif method == "r_learner":
        cate = _r_learner(x_train, y_train, w_train, x_test, seed)
    else:
        raise ValidationError(f"Unknown learner: {method}")

    test = test.copy()
    test["cate"] = cate
    ate = float(np.mean(cate))
    return {
        "method": method,
        "ate_holdout_mean_cate": ate,
        "n_train": int(len(train)),
        "n_test": int(len(test)),
        "cate_preview": test["cate"].head(20).tolist(),
        "test_index": test.index.tolist(),
        "cate": test["cate"].to_numpy().tolist(),
        "y_test": test[outcome].to_numpy().tolist(),
        "w_test": test[treatment_col].to_numpy().tolist(),
        "individual_effect_note": (
            "A CATE score is a conditional average. The realized individual "
            "treatment effect is not observed."
        ),
        "seed": seed,
    }


def _r_learner(
    x_train: np.ndarray,
    y_train: np.ndarray,
    w_train: np.ndarray,
    x_test: np.ndarray,
    seed: int,
) -> np.ndarray:
    kf = KFold(n_splits=3, shuffle=True, random_state=seed)
    y_hat = np.zeros(len(y_train))
    w_hat = np.zeros(len(w_train))
    for tr, te in kf.split(x_train):
        y_model = Ridge(alpha=1.0)
        y_model.fit(x_train[tr], y_train[tr])
        y_hat[te] = y_model.predict(x_train[te])
        w_model = LogisticRegression(max_iter=200)
        w_model.fit(x_train[tr], w_train[tr])
        w_hat[te] = w_model.predict_proba(x_train[te])[:, 1]
    y_res = y_train - y_hat
    w_res = w_train - w_hat
    # Weighted regression of residualized outcome on X, weights w_res^2
    weights = np.clip(w_res**2, 1e-6, None)
    target = np.divide(y_res, w_res, out=np.zeros_like(y_res), where=np.abs(w_res) > 1e-6)
    model = Ridge(alpha=1.0)
    model.fit(x_train, target, sample_weight=weights)
    return np.asarray(model.predict(x_test))


def estimate_doubly_robust(
    frame: pd.DataFrame,
    outcome: str,
    treatment_col: str,
    features: list[str],
    seed: int = 42,
) -> dict[str, Any]:
    """Cross-fitted AIPW estimator of the ATE."""
    _check_features(features)
    data = frame[[outcome, treatment_col, *features]].dropna()
    x = data[features].to_numpy(float)
    y = data[outcome].to_numpy(float)
    w = data[treatment_col].to_numpy(int)
    kf = KFold(n_splits=3, shuffle=True, random_state=seed)
    scores = np.zeros(len(data))
    for tr, te in kf.split(x):
        m1, m0 = _base_model(seed), _base_model(seed + 1)
        m1.fit(x[tr][w[tr] == 1], y[tr][w[tr] == 1])
        m0.fit(x[tr][w[tr] == 0], y[tr][w[tr] == 0])
        ps = LogisticRegression(max_iter=200)
        ps.fit(x[tr], w[tr])
        e = np.clip(ps.predict_proba(x[te])[:, 1], 0.05, 0.95)
        mu1, mu0 = m1.predict(x[te]), m0.predict(x[te])
        wt, yt = w[te], y[te]
        scores[te] = (mu1 - mu0) + wt * (yt - mu1) / e - (1 - wt) * (yt - mu0) / (1 - e)
    ate = float(scores.mean())
    se = float(scores.std(ddof=1) / np.sqrt(len(scores)))
    return {
        "method": "doubly_robust_aipw",
        "ate": ate,
        "se": se,
        "ci": [ate - 1.96 * se, ate + 1.96 * se],
        "n": int(len(data)),
        "cross_fit": True,
    }


def try_econml_causal_forest(
    frame: pd.DataFrame,
    outcome: str,
    treatment_col: str,
    features: list[str],
    seed: int = 42,
) -> dict[str, Any]:
    try:
        from econml.dml import CausalForestDML
    except ImportError as exc:
        return {"available": False, "reason": str(exc)}
    data = frame[[outcome, treatment_col, *features]].dropna()
    model = CausalForestDML(random_state=seed, n_estimators=100)
    model.fit(
        data[outcome].to_numpy(),
        data[treatment_col].to_numpy(),
        X=data[features].to_numpy(),
    )
    cate = model.effect(data[features].to_numpy())
    return {
        "available": True,
        "method": "econml_causal_forest",
        "ate": float(np.mean(cate)),
        "cate_mean": float(np.mean(cate)),
        "n": int(len(data)),
    }
