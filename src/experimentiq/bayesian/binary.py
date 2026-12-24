"""Beta-Binomial Bayesian analysis for conversion metrics.

With a Beta(a, b) prior and Binomial likelihood, the posterior is
Beta(a + successes, b + failures). For independent arms, Monte Carlo
draws from the two posteriors estimate P(p_t > p_c), expected loss,
and ROPE probabilities.

This is conjugate and exact; MCMC is unnecessary for the standard model.

Bayesian probabilities are not p-values. A high P(p_t > p_c) does not
mean the frequentist Type I error is controlled at 5%.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from scipy.stats import beta as beta_dist

from experimentiq.exceptions import ValidationError


def beta_binomial_ab(
    conversions_control: int,
    n_control: int,
    conversions_treatment: int,
    n_treatment: int,
    prior_alpha: float = 1.0,
    prior_beta: float = 1.0,
    rope: float = 0.0,
    practical_effect: float = 0.0,
    n_draws: int = 20000,
    seed: int = 42,
    credible_level: float = 0.95,
    higher_is_better: bool = True,
) -> dict[str, Any]:
    """Beta-Binomial comparison of two conversion rates.

    ``lift`` is always treatment minus control in natural units. When
    ``higher_is_better`` is False (for example churn or refund rates), the
    probability of superiority, the practical-improvement probability and the
    expected losses are oriented so that a *lower* treatment rate is better.
    """
    if min(n_control, n_treatment) <= 0:
        raise ValidationError("sample sizes must be positive")
    if not (0 <= conversions_control <= n_control and 0 <= conversions_treatment <= n_treatment):
        raise ValidationError("conversions must lie between 0 and n")
    if prior_alpha <= 0 or prior_beta <= 0:
        raise ValidationError("Beta prior parameters must be positive")

    post_c = (prior_alpha + conversions_control, prior_beta + n_control - conversions_control)
    post_t = (prior_alpha + conversions_treatment, prior_beta + n_treatment - conversions_treatment)
    rng = np.random.default_rng(seed)
    draws_c = rng.beta(*post_c, size=n_draws)
    draws_t = rng.beta(*post_t, size=n_draws)
    lift = draws_t - draws_c
    sign = 1.0 if higher_is_better else -1.0
    improvement = sign * lift
    p_superior = float((improvement > 0).mean())
    p_practical = float((improvement > practical_effect).mean())
    expected_loss_ship = float(np.maximum(-improvement, 0).mean())
    expected_loss_keep = float(np.maximum(improvement, 0).mean())
    rope_half = abs(rope)
    p_rope = float((np.abs(lift) <= rope_half).mean()) if rope_half > 0 else 0.0
    alpha_ci = (1 - credible_level) / 2
    ci_c = beta_dist.ppf([alpha_ci, 1 - alpha_ci], *post_c)
    ci_t = beta_dist.ppf([alpha_ci, 1 - alpha_ci], *post_t)
    lift_ci = np.quantile(lift, [alpha_ci, 1 - alpha_ci])

    # Prior sensitivity: weakly informative vs uniform vs Jeffreys
    sensitivity = []
    for name, a, b in [("uniform", 1.0, 1.0), ("jeffreys", 0.5, 0.5), ("weak_success", 2.0, 8.0)]:
        pc = (a + conversions_control, b + n_control - conversions_control)
        pt = (a + conversions_treatment, b + n_treatment - conversions_treatment)
        dc = rng.beta(*pc, size=n_draws // 2)
        dt = rng.beta(*pt, size=n_draws // 2)
        sensitivity.append(
            {
                "prior": name,
                "alpha": a,
                "beta": b,
                "p_superiority": float((sign * (dt - dc) > 0).mean()),
                "posterior_mean_lift": float((dt - dc).mean()),
            }
        )

    # Plot grid covering the bulk of both posteriors (0.01%–99.99% quantiles),
    # so the densities are visible instead of being squeezed into [0, 1].
    lo = min(beta_dist.ppf(1e-4, *post_c), beta_dist.ppf(1e-4, *post_t))
    hi = max(beta_dist.ppf(1 - 1e-4, *post_c), beta_dist.ppf(1 - 1e-4, *post_t))
    grid = np.linspace(lo, hi, 200)
    return {
        "model": "beta_binomial",
        "prior": {"alpha": prior_alpha, "beta": prior_beta},
        "posterior_control": {
            "alpha": post_c[0],
            "beta": post_c[1],
            "mean": post_c[0] / sum(post_c),
        },
        "posterior_treatment": {
            "alpha": post_t[0],
            "beta": post_t[1],
            "mean": post_t[0] / sum(post_t),
        },
        "credible_interval_control": [float(ci_c[0]), float(ci_c[1])],
        "credible_interval_treatment": [float(ci_t[0]), float(ci_t[1])],
        "posterior_mean_lift": float(lift.mean()),
        "credible_interval_lift": [float(lift_ci[0]), float(lift_ci[1])],
        "higher_is_better": higher_is_better,
        "probability_of_superiority": p_superior,
        "probability_practical_improvement": p_practical,
        "expected_loss_ship": expected_loss_ship,
        "expected_loss_keep_control": expected_loss_keep,
        "rope": rope_half,
        "probability_in_rope": p_rope,
        "prior_sensitivity": sensitivity,
        "posterior_grid": {
            "x": grid.tolist(),
            "control": beta_dist.pdf(grid, *post_c).tolist(),
            "treatment": beta_dist.pdf(grid, *post_t).tolist(),
        },
        "n_draws": n_draws,
        "seed": seed,
        "interpretation_note": (
            "probability_of_superiority is a posterior probability, not a p-value "
            "and not a Type I error rate."
        ),
        "mcmc_used": False,
    }
