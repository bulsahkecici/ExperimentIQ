"""Bayesian analysis for continuous and revenue metrics.

The default method is the Bayesian bootstrap (Rubin, 1981), which does not
assume normality and remains usable for skewed revenue. A two-part
zero-inflated summary is reported for revenue: conversion probability and
spend among converters.

PyMC is used only when the optional extra is installed and MCMC is requested.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from experimentiq.exceptions import InsufficientDataError


def bayesian_bootstrap_means(
    control: np.ndarray,
    treatment: np.ndarray,
    n_draws: int = 4000,
    seed: int = 42,
    practical_effect: float = 0.0,
    credible_level: float = 0.95,
    max_cells: int = 2_000_000,
    higher_is_better: bool = True,
) -> dict[str, Any]:
    """Bayesian bootstrap of the difference in means (treatment minus control).

    With ``higher_is_better=False`` the superiority probability and expected
    loss treat a lower treatment mean as the improvement.
    """
    c = np.asarray(control, dtype=float)
    t = np.asarray(treatment, dtype=float)
    c, t = c[~np.isnan(c)], t[~np.isnan(t)]
    if c.size == 0 or t.size == 0:
        raise InsufficientDataError("empty sample")
    rng = np.random.default_rng(seed)

    def _bb_means(x: np.ndarray) -> np.ndarray:
        # Dirichlet(1, ..., 1) weights are normalized Exp(1) draws. They are
        # generated in chunks so memory stays bounded (~max_cells floats)
        # instead of n_draws * n, which reaches gigabytes for 100k users.
        out = np.empty(n_draws)
        chunk = max(1, min(n_draws, max_cells // max(x.size, 1)))
        for start in range(0, n_draws, chunk):
            stop = min(start + chunk, n_draws)
            weights = rng.standard_exponential((stop - start, x.size))
            out[start:stop] = (weights @ x) / weights.sum(axis=1)
        return out

    mean_c = _bb_means(c)
    mean_t = _bb_means(t)
    lift = mean_t - mean_c
    improvement = lift if higher_is_better else -lift
    return {
        "model": "bayesian_bootstrap",
        "posterior_mean_control": float(mean_c.mean()),
        "posterior_mean_treatment": float(mean_t.mean()),
        "posterior_mean_lift": float(lift.mean()),
        "credible_interval_lift": [
            float(np.quantile(lift, (1 - credible_level) / 2)),
            float(np.quantile(lift, 1 - (1 - credible_level) / 2)),
        ],
        "credible_level": credible_level,
        "higher_is_better": higher_is_better,
        "probability_of_superiority": float((improvement > 0).mean()),
        "probability_practical_improvement": float((improvement > practical_effect).mean()),
        "expected_loss_ship": float(np.maximum(-improvement, 0).mean()),
        "n_draws": n_draws,
        "seed": seed,
        "mcmc_used": False,
        "interpretation_note": "Bayesian bootstrap posterior over the mean; not a p-value.",
    }


def revenue_model(
    control: np.ndarray,
    treatment: np.ndarray,
    n_draws: int = 4000,
    seed: int = 42,
    higher_is_better: bool = True,
) -> dict[str, Any]:
    c = np.asarray(control, dtype=float)
    t = np.asarray(treatment, dtype=float)
    c, t = c[~np.isnan(c)], t[~np.isnan(t)]
    overall = bayesian_bootstrap_means(
        c, t, n_draws=n_draws, seed=seed, higher_is_better=higher_is_better
    )
    c_pos, t_pos = c[c > 0], t[t > 0]
    two_part = None
    if c_pos.size and t_pos.size:
        two_part = bayesian_bootstrap_means(
            c_pos, t_pos, n_draws=n_draws, seed=seed + 1, higher_is_better=higher_is_better
        )
    return {
        "model": "zero_inflated_revenue_summary",
        "share_zero_control": float((c == 0).mean()) if c.size else None,
        "share_zero_treatment": float((t == 0).mean()) if t.size else None,
        "overall": overall,
        "conditional_on_positive": two_part,
        "heavy_tail_note": (
            "Revenue is often zero-inflated and heavy-tailed. Means remain the "
            "decision estimand for total revenue, but tail risk should be inspected."
        ),
    }


def try_pymc_normal_model(
    control: np.ndarray,
    treatment: np.ndarray,
    draws: int = 500,
    tune: int = 500,
    seed: int = 42,
) -> dict[str, Any]:
    """Optional MCMC model. Returns diagnostics when PyMC is available."""
    try:
        import arviz as az
        import pymc as pm
    except ImportError as exc:
        return {
            "available": False,
            "reason": f"PyMC/ArviZ not installed: {exc}",
            "mcmc_used": False,
        }

    c = np.asarray(control, dtype=float)
    t = np.asarray(treatment, dtype=float)
    with pm.Model():
        mu_c = pm.Normal("mu_c", mu=float(np.mean(c)), sigma=float(np.std(c) + 1e-6) * 2)
        mu_t = pm.Normal("mu_t", mu=float(np.mean(t)), sigma=float(np.std(t) + 1e-6) * 2)
        sigma_c = pm.HalfNormal("sigma_c", sigma=float(np.std(c) + 1e-6) * 2)
        sigma_t = pm.HalfNormal("sigma_t", sigma=float(np.std(t) + 1e-6) * 2)
        pm.Normal("obs_c", mu=mu_c, sigma=sigma_c, observed=c)
        pm.Normal("obs_t", mu=mu_t, sigma=sigma_t, observed=t)
        pm.Deterministic("lift", mu_t - mu_c)
        idata = pm.sample(draws=draws, tune=tune, random_seed=seed, progressbar=False, chains=2)
    summary = az.summary(idata, var_names=["mu_c", "mu_t", "lift"])
    divergences = (
        int(idata.sample_stats["diverging"].sum()) if "diverging" in idata.sample_stats else 0
    )
    return {
        "available": True,
        "mcmc_used": True,
        "r_hat": {k: float(v) for k, v in summary["r_hat"].to_dict().items()},
        "ess_bulk": {k: float(v) for k, v in summary["ess_bulk"].to_dict().items()},
        "divergences": divergences,
        "lift_mean": float(idata.posterior["lift"].mean()),
        "note": "Normal likelihood is a convenience model and is a poor fit for raw revenue.",
    }
