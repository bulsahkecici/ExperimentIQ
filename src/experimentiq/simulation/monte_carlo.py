"""Monte Carlo validation of error rates, coverage, power, and variance reduction."""

from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from typing import Any

import numpy as np
import pandas as pd

from experimentiq.design.power import power_binary
from experimentiq.design.sample_size import sample_size_binary
from experimentiq.frequentist.proportions import two_proportion_test
from experimentiq.pipeline import compare_arms
from experimentiq.sequential.monitor import peeking_false_positive_rate
from experimentiq.simulation.criteria import (
    CONFIDENCE,
    CUPED_TOLERANCE,
    LIMITS,
    POWER_TOLERANCE,
    check_mean,
    check_power,
    check_rate,
    overall_status,
)
from experimentiq.simulation.generator import generate_cuped_data, generate_experiment
from experimentiq.variance_reduction.cuped import cuped_adjust

# Fixed before the runs; see experimentiq.simulation.criteria. A criterion counts as
# accepted only when the 99% Monte Carlo interval lies inside it.
ACCEPTANCE = {
    "aa_type_i_max": LIMITS["type_i"][1],
    "coverage_min": LIMITS["coverage"][1],
    "power_tolerance": POWER_TOLERANCE,
    "cuped_variance_reduction_tolerance": CUPED_TOLERANCE,
    "multi_arm_fwer_max": LIMITS["fwer"][1],
    "mc_confidence": CONFIDENCE,
}


# Repetitions per scenario. Quick mode is a smoke test: its Monte Carlo standard error
# (about 0.01 for a 5% rate) is too large to accept or reject the criteria. Full mode
# has a standard error near 0.002, so a rate of 5% can be told from the limit of 6%.
REPETITIONS: dict[str, dict[str, int]] = {
    "quick": {
        "aa": 500,
        "aa_users": 800,
        "power": 200,
        "cuped": 100,
        "peeking": 400,
        "multi_arm": 400,
    },
    "full": {
        "aa": 10_000,
        "aa_users": 1500,
        "power": 10_000,
        "cuped": 10_000,
        "peeking": 10_000,
        "multi_arm": 10_000,
    },
}


def _mc_se(rate: float, n: int) -> float:
    return float(np.sqrt(max(rate * (1 - rate), 0) / n))


def _accept(**checks: dict[str, Any]) -> dict[str, Any]:
    """The checks of a scenario, with one ``accepted_`` flag each."""
    flags = {f"accepted_{name}": check["status"] == "PASS" for name, check in checks.items()}
    return {**flags, "checks": checks, "status": overall_status(checks)}


def run_aa_type_i(n_sims: int, n_users: int, seed: int, alpha: float = 0.05) -> dict[str, Any]:
    rejects = 0
    covers = 0
    estimates = []
    for i in range(n_sims):
        frame = generate_experiment(
            n_users=n_users, baseline=0.12, absolute_effect=0.0, seed=seed + i, scenario="aa"
        )
        c = frame.loc[frame["variant"] == "control", "converted"].to_numpy()
        t = frame.loc[frame["variant"] == "treatment", "converted"].to_numpy()
        result = two_proportion_test(c, t)
        rejects += int(result.p_value is not None and result.p_value < alpha)
        if result.ci is not None:
            covers += int(result.ci.low <= 0 <= result.ci.high)
        estimates.append(result.estimate)
    type_i = rejects / n_sims
    coverage = covers / n_sims
    return {
        "scenario": "aa",
        "n_sims": n_sims,
        "n_users": n_users,
        "type_i_error": type_i,
        "type_i_mc_se": _mc_se(type_i, n_sims),
        "coverage": coverage,
        "coverage_mc_se": _mc_se(coverage, n_sims),
        "bias": float(np.mean(estimates)),
        "rmse": float(np.sqrt(np.mean(np.square(estimates)))),
        **_accept(
            type_i=check_rate("type_i", rejects, n_sims),
            coverage=check_rate("coverage", covers, n_sims),
        ),
    }


def run_power(n_sims: int, seed: int, alpha: float = 0.05) -> dict[str, Any]:
    design = sample_size_binary(0.10, mde_absolute=0.03, alpha=alpha, power=0.80)
    n_arm = design["n_control"]
    rejects = 0
    estimates = []
    for i in range(n_sims):
        frame = generate_experiment(
            n_users=n_arm * 2,
            baseline=0.10,
            absolute_effect=0.03,
            seed=seed + 1000 + i,
            scenario="positive",
        )
        c = frame.loc[frame["variant"] == "control", "converted"].to_numpy()
        t = frame.loc[frame["variant"] == "treatment", "converted"].to_numpy()
        result = two_proportion_test(c, t)
        rejects += int(
            result.p_value is not None and result.p_value < alpha and result.estimate > 0
        )
        estimates.append(result.estimate)
    empirical = rejects / n_sims
    analytic = power_binary(0.10, 0.13, design["n_control"], design["n_treatment"], alpha=alpha)[
        "power"
    ]
    return {
        "scenario": "positive_mde",
        "n_sims": n_sims,
        "planned": design,
        "empirical_power": empirical,
        "empirical_power_mc_se": _mc_se(empirical, n_sims),
        "analytic_power": analytic,
        "bias": float(np.mean(estimates) - 0.03),
        "rmse": float(np.sqrt(np.mean((np.array(estimates) - 0.03) ** 2))),
        **_accept(power=check_power(rejects, n_sims, float(analytic))),
    }


def run_cuped(n_sims: int, seed: int) -> dict[str, Any]:
    reductions = []
    raw_err = []
    adj_err = []
    type_i = 0
    covers = 0
    for i in range(n_sims):
        data = generate_cuped_data(n=800, rho=0.6, effect=0.0, seed=seed + 2000 + i)
        result = cuped_adjust(data, outcome="revenue", covariate="pre_experiment_revenue")
        reductions.append(result["variance_reduction"])
        raw_err.append(result["raw"]["estimate"])
        adj_err.append(result["adjusted"]["estimate"])
        p_value = result["adjusted"]["p_value"]
        type_i += int(p_value is not None and p_value < 0.05)
        ci = result["adjusted"]["ci"]
        covers += int(ci["low"] <= 0 <= ci["high"])
    mean_red = float(np.mean(reductions))
    return {
        "scenario": "cuped_aa",
        "n_sims": n_sims,
        "mean_variance_reduction": mean_red,
        "raw_bias": float(np.mean(raw_err)),
        "adjusted_bias": float(np.mean(adj_err)),
        "adjusted_type_i": type_i / n_sims,
        "adjusted_type_i_mc_se": _mc_se(type_i / n_sims, n_sims),
        "adjusted_coverage": covers / n_sims,
        "adjusted_coverage_mc_se": _mc_se(covers / n_sims, n_sims),
        **_accept(
            variance_reduction=check_mean(
                mean_red,
                float(np.std(reductions, ddof=1) / np.sqrt(n_sims)),
                expected=0.6**2,
                tolerance=CUPED_TOLERANCE,
            ),
            type_i=check_rate("type_i", type_i, n_sims),
            coverage=check_rate("coverage", covers, n_sims),
        ),
    }


def run_multi_arm(n_sims: int, seed: int, n_per_arm: int = 500, arms: int = 3) -> dict[str, Any]:
    """Global null A/B/n test: every arm has the control rate.

    Reports the family-wise error rate of the Holm-adjusted comparisons, the
    same rate without adjustment, and the joint coverage of the Bonferroni
    simultaneous intervals.
    """
    rng = np.random.default_rng(seed + 5000)
    labels = ["control", *[f"arm{i + 1}" for i in range(arms)]]
    any_holm = any_raw = joint_cover = 0
    for _ in range(n_sims):
        units = pd.DataFrame(
            {
                "user_id": np.arange(n_per_arm * len(labels)),
                "variant": np.repeat(labels, n_per_arm),
                "converted": rng.binomial(1, 0.10, n_per_arm * len(labels)),
            }
        )
        out = compare_arms(
            units,
            metric="converted",
            metric_type="binary",
            unit_col="user_id",
            control_label="control",
            treatment_labels=labels[1:],
            alpha=0.05,
        )
        results = out["family"]["results"]
        any_holm += int(any(r["reject"] for r in results))
        any_raw += int(any(r["p_value"] < 0.05 for r in results))
        joint_cover += int(all(t[0].ci.low <= 0 <= t[0].ci.high for t in out["tests"].values()))
    fwer = any_holm / n_sims
    return {
        "scenario": "abn_global_null",
        "n_sims": n_sims,
        "n_treatment_arms": arms,
        "n_per_arm": n_per_arm,
        "fwer_holm": fwer,
        "fwer_holm_mc_se": _mc_se(fwer, n_sims),
        "fwer_unadjusted": any_raw / n_sims,
        "fwer_unadjusted_mc_se": _mc_se(any_raw / n_sims, n_sims),
        "joint_coverage_bonferroni": joint_cover / n_sims,
        "joint_coverage_mc_se": _mc_se(joint_cover / n_sims, n_sims),
        **_accept(
            fwer=check_rate("fwer", any_holm, n_sims),
            joint_coverage=check_rate("coverage", joint_cover, n_sims),
        ),
    }


def _run_peeking(n_sims: int, seed: int) -> dict[str, Any]:
    result = peeking_false_positive_rate(n_sims=n_sims, seed=seed)
    count = round(result["obrien_fleming_type_i"] * n_sims)
    return {**result, **_accept(obrien_fleming_type_i=check_rate("type_i", count, n_sims))}


def run_validation(mode: str = "quick", seed: int = 42, workers: int = 1) -> dict[str, Any]:
    if mode not in REPETITIONS:
        raise ValueError(f"mode must be one of {sorted(REPETITIONS)}")
    reps = REPETITIONS[mode]
    t0 = time.perf_counter()
    jobs: dict[str, tuple[Callable[..., dict[str, Any]], dict[str, int]]] = {
        "aa": (run_aa_type_i, {"n_sims": reps["aa"], "n_users": reps["aa_users"]}),
        "power": (run_power, {"n_sims": reps["power"]}),
        "cuped": (run_cuped, {"n_sims": reps["cuped"]}),
        "peeking": (_run_peeking, {"n_sims": reps["peeking"]}),
        "multi_arm": (run_multi_arm, {"n_sims": reps["multi_arm"]}),
    }
    if workers > 1:
        with ProcessPoolExecutor(min(workers, len(jobs))) as pool:
            futures = {k: pool.submit(run, seed=seed, **args) for k, (run, args) in jobs.items()}
            results = {k: future.result() for k, future in futures.items()}
    else:
        results = {k: run(seed=seed, **args) for k, (run, args) in jobs.items()}
    return {
        "mode": mode,
        "seed": seed,
        "acceptance_criteria": ACCEPTANCE,
        "repetitions": reps,
        **results,
        "runtime_seconds": time.perf_counter() - t0,
    }
