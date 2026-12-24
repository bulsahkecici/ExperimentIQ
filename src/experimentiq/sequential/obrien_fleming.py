"""O'Brien-Fleming-type group-sequential boundaries via Lan-DeMets alpha spending.

The Lan-DeMets O'Brien-Fleming-like spending function for a one-sided level
a is

    a(t) = 2 - 2 * Phi(z_{1 - a/2} / sqrt(t)).

A two-sided symmetric design at overall level alpha spends a = alpha/2 on each
side, so the cumulative two-sided spend is

    alpha(t) = 2 * [2 - 2 * Phi(z_{1 - alpha/4} / sqrt(t))].

This is the convention of gsDesign (``sfLDOF`` with ``test.type = 2``), rpact
(``asOF``) and SAS PROC SEQDESIGN. For five equally spaced looks at
alpha = 0.05 it gives 4.877, 3.357, 2.680, 2.290, 2.031. Boundaries are computed
exactly (up to quadrature error) by recursive numerical integration of the
joint distribution of the sequential Z statistics (Armitage, McPherson and
Rowe, 1969; Jennison and Turnbull, 2000, chapter 19): at look k the boundary
b_k solves

    P(|Z_1| < b_1, ..., |Z_{k-1}| < b_{k-1}, |Z_k| >= b_k) = alpha(t_k) - alpha(t_{k-1}).

The incremental spend is therefore used exactly, and the overall two-sided
Type I error equals alpha(t_K) (= alpha when the last look is at t = 1).

References
----------
- O'Brien and Fleming, 1979, Biometrics.
- Lan and DeMets, 1983, Biometrika.
- Armitage, McPherson and Rowe, 1969, JRSS-A.
- Jennison and Turnbull, Group Sequential Methods with Applications to
  Clinical Trials, 2000.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from scipy.optimize import brentq
from scipy.stats import norm

from experimentiq.exceptions import ValidationError

GRID_POINTS = 801  # odd, for Simpson's rule
MAX_BOUNDARY = 12.0


def obf_spend(t: float, alpha: float = 0.05) -> float:
    """Cumulative two-sided alpha spent at information fraction ``t``.

    Each side spends ``alpha / 2`` through the Lan-DeMets O'Brien-Fleming
    function, so ``obf_spend(1, alpha) == alpha``.
    """
    if not 0 < t <= 1:
        raise ValidationError("information fraction must be in (0, 1]")
    z = float(norm.ppf(1 - alpha / 4))
    per_side = 2 - 2 * norm.cdf(z / np.sqrt(t))
    return float(2 * per_side)


def _simpson_weights(n: int, h: float) -> np.ndarray:
    w = np.ones(n)
    w[1:-1:2] = 4.0
    w[2:-1:2] = 2.0
    return w * h / 3.0


def _crossing_probability(
    grid: np.ndarray, density: np.ndarray, weights: np.ndarray, delta: float, threshold: float
) -> float:
    """P(continued to the previous look and |S_k| >= threshold) on the score scale."""
    sd = np.sqrt(delta)
    outside = norm.sf((threshold - grid) / sd) + norm.cdf((-threshold - grid) / sd)
    return float(np.sum(weights * density * outside))


def _excess(
    zk: float,
    grid: np.ndarray,
    density: np.ndarray,
    weights: np.ndarray,
    delta: float,
    t: float,
    inc: float,
) -> float:
    """Crossing probability at boundary ``zk`` minus the alpha to spend."""
    return _crossing_probability(grid, density, weights, delta, zk * np.sqrt(t)) - inc


def boundary_crossing_probability(
    information_fractions: list[float], z_boundaries: list[float]
) -> float:
    """Null probability that |Z_k| >= z_k at some look, for given boundaries.

    Uses the same recursive integration as :func:`lan_demets_obf_bounds`. It
    lets the integrator be checked against classical fixed-boundary designs
    (Pocock 1977; O'Brien and Fleming 1979) independently of any spending
    function.
    """
    if len(information_fractions) != len(z_boundaries) or not z_boundaries:
        raise ValidationError("one boundary per information fraction is required")
    total = 0.0
    prev_t = 0.0
    grid = np.zeros(1)
    density = np.ones(1)
    weights = np.ones(1)
    for k, (t, z) in enumerate(zip(information_fractions, z_boundaries, strict=True)):
        delta = t - prev_t
        if delta <= 0:
            raise ValidationError("information fractions must be strictly increasing")
        if k == 0:
            total += float(2 * norm.sf(z))
        else:
            total += _crossing_probability(grid, density, weights, delta, z * np.sqrt(t))
        c = z * np.sqrt(t)
        new_grid = np.linspace(-c, c, GRID_POINTS)
        sd = np.sqrt(delta)
        if k == 0:
            density = norm.pdf(new_grid / sd) / sd
        else:
            kernel = norm.pdf((new_grid[:, None] - grid[None, :]) / sd) / sd
            density = kernel @ (weights * density)
        grid = new_grid
        weights = _simpson_weights(GRID_POINTS, new_grid[1] - new_grid[0])
        prev_t = t
    return total


def lan_demets_obf_bounds(
    information_fractions: list[float],
    alpha: float = 0.05,
    spending_time: list[float] | None = None,
) -> dict[str, Any]:
    """Two-sided symmetric efficacy boundaries on the Z scale.

    ``information_fractions`` determine the correlation between looks and
    ``spending_time`` the alpha spent at each look. They are the same unless the
    planned maximum was exceeded, when the spending time is capped at 1.
    """
    if not information_fractions:
        raise ValidationError("at least one look is required")
    if not 0 < alpha < 1:
        raise ValidationError("alpha must be in (0, 1)")
    fractions = [float(t) for t in information_fractions]
    if any(t <= 0 or t > 1 for t in fractions):
        raise ValidationError("information fractions must be in (0, 1]")
    if any(b <= a for a, b in zip(fractions, fractions[1:], strict=False)):
        raise ValidationError("information fractions must be strictly increasing")
    spend_at = fractions if spending_time is None else [float(t) for t in spending_time]
    if len(spend_at) != len(fractions):
        raise ValidationError("one spending time per information fraction is required")

    spent: list[float] = []
    incremental: list[float] = []
    z_bounds: list[float] = []
    prev_spend = 0.0
    prev_t = 0.0
    # Sub-density of the score S(t) = Z(t) * sqrt(t) on the continuation region.
    grid = np.zeros(1)
    density = np.ones(1)
    weights = np.ones(1)
    for k, t in enumerate(fractions):
        cum = obf_spend(spend_at[k], alpha=alpha)
        inc = max(cum - prev_spend, 0.0)
        delta = t - prev_t
        if k == 0:
            z = float(norm.ppf(1 - inc / 2)) if inc > 0 else MAX_BOUNDARY
            z = min(z, MAX_BOUNDARY)
        else:
            args = (grid, density, weights, delta, t, inc)
            if inc <= 0 or _excess(MAX_BOUNDARY, *args) >= 0:
                z = MAX_BOUNDARY
            else:
                z = float(brentq(_excess, 1e-6, MAX_BOUNDARY, args=args, xtol=1e-10))
        # Propagate the density of S on the new continuation region |S| < z*sqrt(t).
        c = z * np.sqrt(t)
        new_grid = np.linspace(-c, c, GRID_POINTS)
        sd = np.sqrt(delta)
        if k == 0:
            new_density = norm.pdf(new_grid / sd) / sd
        else:
            kernel = norm.pdf((new_grid[:, None] - grid[None, :]) / sd) / sd
            new_density = kernel @ (weights * density)
        grid, density = new_grid, new_density
        weights = _simpson_weights(GRID_POINTS, new_grid[1] - new_grid[0])
        spent.append(cum)
        incremental.append(inc)
        z_bounds.append(z)
        prev_spend, prev_t = cum, t

    return {
        "method": "lan_demets_obrien_fleming",
        "computation": "recursive_numerical_integration",
        "alpha": alpha,
        "information_fractions": fractions,
        "alpha_spent_cumulative": spent,
        "alpha_spent_incremental": incremental,
        "z_boundaries": z_bounds,
        "nominal_p_boundaries": [float(2 * norm.sf(z)) for z in z_bounds],
        "spending": "alpha/2 per side, Lan-DeMets O'Brien-Fleming (gsDesign sfLDOF convention)",
        "reference": "Lan & DeMets 1983; O'Brien & Fleming 1979; Armitage, McPherson & Rowe 1969",
    }


def pocock_bounds(n_looks: int, alpha: float = 0.05) -> dict[str, Any]:
    """Approximate Pocock constant boundary for equally spaced looks.

    The exact Pocock constant depends on the joint distribution of the
    sequential statistics. This implementation uses the commonly cited
    two-sided 5% constants for 2-5 looks and a Bonferroni bound otherwise,
    which is conservative.
    """
    table = {1: 1.960, 2: 2.178, 3: 2.289, 4: 2.361, 5: 2.413}
    z = table.get(n_looks) if alpha == 0.05 else None
    if z is None:
        z = float(norm.ppf(1 - alpha / (2 * n_looks)))
    return {
        "method": "pocock_approx",
        "n_looks": n_looks,
        "z_boundary": z,
        "note": "Pocock spends alpha more aggressively at early looks than O'Brien-Fleming.",
    }
