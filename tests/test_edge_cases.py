"""Edge cases and input validation for the engine's public functions.

Each test asserts a behaviour (an error with a clear message, or a documented
fallback), not just that a line runs.
"""

from __future__ import annotations

import importlib.util
import runpy
import sys

import numpy as np
import pandas as pd
import pytest

from experimentiq.bayesian.binary import beta_binomial_ab
from experimentiq.bayesian.continuous import (
    bayesian_bootstrap_means,
    revenue_model,
    try_pymc_normal_model,
)
from experimentiq.business.impact import estimate_impact
from experimentiq.data_quality.schema import apply_mapping, load_table, schema_summary
from experimentiq.decision.guardrails import evaluate_guardrails
from experimentiq.exceptions import InsufficientDataError, ValidationError
from experimentiq.frequentist.bootstrap import bootstrap_ci, cluster_bootstrap_ci
from experimentiq.frequentist.equivalence import non_inferiority, tost_equivalence
from experimentiq.randomization.srm import sample_ratio_mismatch
from experimentiq.simulation.generator import generate_experiment
from experimentiq.variance_reduction.cupac import cupac_adjust
from experimentiq.variance_reduction.cuped import cuped_adjust, cuped_theta

# --- Beta-Binomial ------------------------------------------------------------


@pytest.mark.parametrize(
    ("args", "kwargs", "message"),
    [
        ((0, 0, 5, 100), {}, "sample sizes must be positive"),
        ((120, 100, 5, 100), {}, "between 0 and n"),
        ((-1, 100, 5, 100), {}, "between 0 and n"),
        ((10, 100, 12, 100), {"prior_alpha": 0.0}, "prior parameters must be positive"),
    ],
)
def test_beta_binomial_rejects_invalid_inputs(args, kwargs, message):
    with pytest.raises(ValidationError, match=message):
        beta_binomial_ab(*args, **kwargs)


# --- Bayesian bootstrap and revenue model --------------------------------------


def test_bayesian_bootstrap_rejects_an_empty_arm_after_dropping_nans():
    with pytest.raises(InsufficientDataError):
        bayesian_bootstrap_means(np.array([np.nan, np.nan]), np.array([1.0, 2.0]))


def test_revenue_model_without_positive_values_has_no_conditional_part():
    zeros = np.zeros(50)
    result = revenue_model(zeros, zeros, n_draws=200)
    assert result["conditional_on_positive"] is None
    assert result["share_zero_control"] == 1.0
    assert result["share_zero_treatment"] == 1.0


@pytest.mark.skipif(
    importlib.util.find_spec("pymc") is None, reason="optional PyMC extra not installed"
)
def test_pymc_model_recovers_the_true_lift_and_converges():
    rng = np.random.default_rng(7)
    control = rng.normal(10.0, 2.0, 400)
    treatment = rng.normal(10.5, 2.0, 400)
    result = try_pymc_normal_model(control, treatment, draws=400, tune=400, seed=7)
    assert result["available"] is True and result["mcmc_used"] is True
    assert result["divergences"] == 0
    assert all(v < 1.05 for v in result["r_hat"].values())
    assert all(v > 200 for v in result["ess_bulk"].values())
    # Posterior mean of the lift within 4 standard errors of the sample difference.
    se = np.sqrt(control.var(ddof=1) / control.size + treatment.var(ddof=1) / treatment.size)
    assert abs(result["lift_mean"] - (treatment.mean() - control.mean())) < 4 * se


def test_pymc_model_reports_unavailability(monkeypatch):
    monkeypatch.setitem(sys.modules, "pymc", None)  # makes `import pymc` raise ImportError
    result = try_pymc_normal_model(np.ones(5), np.ones(5))
    assert result == {
        "available": False,
        "reason": result["reason"],
        "mcmc_used": False,
    }
    assert "not installed" in result["reason"]


# --- Business impact ------------------------------------------------------------


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"monthly_users": -1}, "monthly_users must be >= 0"),
        ({"monthly_users": 1000, "horizon_months": 0}, "horizon_months > 0"),
        ({"monthly_users": 1000, "gross_margin": 1.5}, r"gross_margin must be in \[0, 1\]"),
        (
            {"monthly_users": 1000, "metric_type": "mean", "value_per_unit": -2.0},
            "must be non-negative",
        ),
    ],
)
def test_impact_rejects_invalid_business_inputs(kwargs, message):
    with pytest.raises(ValidationError, match=message):
        estimate_impact(0.01, 0.0, 0.02, **kwargs)


# --- CLI -------------------------------------------------------------------------


def test_cli_validate_writes_the_result_file(tmp_path, monkeypatch, capsys):
    from experimentiq import cli

    monkeypatch.setattr(
        cli, "run_validation", lambda mode: {"mode": mode, "runtime_seconds": 0.0, "aa": {}}
    )
    out = tmp_path / "nested" / "validation.json"
    monkeypatch.setattr(
        sys, "argv", ["experimentiq", "validate", "--mode", "quick", "--out", str(out)]
    )
    cli.main()
    assert out.exists()
    assert '"mode": "quick"' in capsys.readouterr().out


def test_cli_runs_as_a_module(monkeypatch, capsys):
    monkeypatch.setattr(
        sys, "argv", ["experimentiq", "sample-size", "--baseline", "0.1", "--mde", "0.02"]
    )
    sys.modules.pop("experimentiq.cli", None)
    runpy.run_module("experimentiq.cli", run_name="__main__")
    assert '"n_total"' in capsys.readouterr().out


# --- Schema ----------------------------------------------------------------------


def test_load_table_rejects_unsupported_formats(tmp_path):
    path = tmp_path / "data.xlsx"
    path.write_bytes(b"")
    with pytest.raises(ValidationError, match="Unsupported file type"):
        load_table(path)


def test_load_table_reads_parquet(tmp_path):
    frame = pd.DataFrame({"user_id": ["a", "b"], "variant": ["control", "treatment"]})
    path = tmp_path / "data.parquet"
    frame.to_parquet(path)
    pd.testing.assert_frame_equal(load_table(path), frame)


def test_apply_mapping_reports_missing_required_columns():
    with pytest.raises(ValidationError, match="Missing required columns"):
        apply_mapping(pd.DataFrame({"user_id": ["a"]}), {"variant": "arm"})


def test_schema_summary_counts_users_and_missing_columns():
    frame = pd.DataFrame({"user_id": ["a", "a", "b"], "revenue": [1.0, 2.0, 3.0]})
    summary = schema_summary(frame)
    assert summary["n_rows"] == 3
    assert summary["n_users"] == 2
    assert summary["missing_required"] == ["variant"]
    assert schema_summary(pd.DataFrame({"x": [1]}))["n_users"] is None


# --- Guardrails ------------------------------------------------------------------


def _units(n_per_arm: int = 200, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    return pd.DataFrame(
        {
            "variant": ["control"] * n_per_arm + ["treatment"] * n_per_arm,
            "latency": rng.normal(100, 10, 2 * n_per_arm),
        }
    )


@pytest.mark.parametrize(
    "spec", [{"margin": 1.0}, {"metric": "latency"}, {"metric": "", "margin": 1.0}]
)
def test_guardrail_spec_requires_metric_and_margin(spec):
    with pytest.raises(ValidationError, match="needs 'metric' and 'margin'"):
        evaluate_guardrails(_units(), [spec])


def test_guardrail_that_cannot_be_tested_is_reported_not_passed():
    tiny = _units(n_per_arm=1)
    [result] = evaluate_guardrails(tiny, [{"metric": "latency", "margin": 5.0}])
    assert "error" in result
    assert result["non_inferior"] is False


# --- Bootstrap -------------------------------------------------------------------


def test_bootstrap_rejects_an_empty_arm():
    with pytest.raises(InsufficientDataError):
        bootstrap_ci(np.array([]), np.array([1.0, 2.0]))


def test_cluster_bootstrap_needs_two_clusters():
    frame = pd.DataFrame(
        {"cluster": ["a", "a"], "variant": ["control", "treatment"], "y": [1.0, 2.0]}
    )
    with pytest.raises(InsufficientDataError, match="at least two clusters"):
        cluster_bootstrap_ci(frame, "cluster", "variant", "y", "control", "treatment", n_boot=10)


def test_cluster_bootstrap_without_a_treated_cluster_has_no_valid_replicates():
    frame = pd.DataFrame(
        {"cluster": ["a", "a", "b", "b"], "variant": ["control"] * 4, "y": [1.0, 2.0, 3.0, 4.0]}
    )
    with pytest.raises(InsufficientDataError, match="no valid replicates"):
        cluster_bootstrap_ci(frame, "cluster", "variant", "y", "control", "treatment", n_boot=20)


def test_cluster_bootstrap_skips_replicates_missing_an_arm():
    # Each cluster holds one arm, so some resamples draw only one arm; those are skipped.
    frame = pd.DataFrame(
        {
            "cluster": ["a", "a", "b", "b", "c", "c"],
            "variant": ["control", "control", "treatment", "treatment", "control", "control"],
            "y": [1.0, 1.2, 2.0, 2.2, 0.9, 1.1],
        }
    )
    result = cluster_bootstrap_ci(
        frame, "cluster", "variant", "y", "control", "treatment", n_boot=200, seed=1
    )
    assert result["ci"]["low"] <= result["estimate"] <= result["ci"]["high"]


# --- Equivalence and non-inferiority --------------------------------------------


def test_equivalence_tests_validate_their_inputs():
    a = np.arange(10, dtype=float)
    with pytest.raises(InsufficientDataError, match="two observations"):
        non_inferiority(np.array([1.0]), a, margin=1.0)
    with pytest.raises(ValidationError, match="'mean' or 'binary'"):
        non_inferiority(a, a, margin=1.0, metric="median")
    with pytest.raises(ValidationError, match="margin must be non-negative"):
        non_inferiority(a, a, margin=-0.1)
    with pytest.raises(ValidationError, match="margin must be positive"):
        tost_equivalence(a, a, margin=0.0)


# --- SRM -------------------------------------------------------------------------


def test_srm_accepts_named_counts_with_positional_ratios():
    result = sample_ratio_mismatch({"control": 500, "treatment": 500}, [0.5, 0.5])
    assert result["p_value"] == pytest.approx(1.0)


@pytest.mark.parametrize(
    ("observed", "expected", "message"),
    [
        ([500, 500], [0.5, 0.3, 0.2], "one entry per observed variant"),
        ([500, 500], [-0.5, 1.5], "non-negative"),
        ([1000], [1.0], "at least two variants"),
        ([0, 0], [0.5, 0.5], "sum to a positive value"),
    ],
)
def test_srm_rejects_inconsistent_inputs(observed, expected, message):
    with pytest.raises(ValidationError, match=message):
        sample_ratio_mismatch(observed, expected)


# --- Simulation scenarios --------------------------------------------------------


def test_unequal_scenario_allocates_seventy_percent_to_treatment():
    frame = generate_experiment(n_users=4000, scenario="unequal", seed=3)
    share = (frame["variant"] == "treatment").mean()
    assert share == pytest.approx(0.7, abs=0.03)


@pytest.mark.parametrize(("scenario", "sign"), [("positive", 1.0), ("negative", -1.0)])
def test_directional_scenarios_default_to_a_three_point_effect(scenario, sign):
    frame = generate_experiment(n_users=100, scenario=scenario, absolute_effect=0.0)
    assert frame.attrs["ground_truth_effect"] == pytest.approx(sign * 0.03)


@pytest.mark.parametrize("scenario", ["heavy_tail", "zero_inflated"])
def test_revenue_scenarios_are_zero_for_non_converters(scenario):
    frame = generate_experiment(n_users=2000, scenario=scenario, seed=5)
    assert (frame.loc[frame["converted"] == 0, "revenue"] == 0).all()
    assert (frame.loc[frame["converted"] == 1, "revenue"] > 0).all()


def test_missing_scenario_removes_about_five_percent_of_revenue():
    frame = generate_experiment(n_users=4000, scenario="missing", seed=9)
    assert frame["revenue"].isna().mean() == pytest.approx(0.05, abs=0.015)


# --- CUPED and CUPAC -------------------------------------------------------------


def test_cuped_theta_validates_alignment_and_handles_a_constant_covariate():
    with pytest.raises(ValidationError, match="must align"):
        cuped_theta(np.ones(3), np.ones(4))
    assert cuped_theta(np.array([1.0, 2.0, 3.0]), np.array([5.0, 5.0, 5.0])) == 0.0


def test_cuped_without_cross_fitting_uses_a_single_theta():
    rng = np.random.default_rng(11)
    pre = rng.normal(50, 10, 1000)
    frame = pd.DataFrame(
        {
            "variant": np.repeat(["control", "treatment"], 500),
            "pre": pre,
            "y": 0.8 * pre + rng.normal(0, 5, 1000),
        }
    )
    result = cuped_adjust(frame, outcome="y", covariate="pre", cross_fit=False)
    expected_theta = np.cov(frame["y"], frame["pre"], ddof=1)[0, 1] / frame["pre"].var(ddof=1)
    assert result["theta"] == pytest.approx(expected_theta)
    assert result["variance_reduction"] > 0.5


def test_cuped_with_a_constant_covariate_skips_the_balance_check():
    frame = pd.DataFrame(
        {
            "variant": np.repeat(["control", "treatment"], 20),
            "pre": 1.0,
            "y": np.arange(40, dtype=float),
        }
    )
    result = cuped_adjust(frame, outcome="y", covariate="pre")
    assert result["covariate_balance_p_value"] is None
    assert result["theta"] == 0.0


def test_cupac_requires_pre_treatment_features():
    frame = generate_experiment(n_users=200)
    with pytest.raises(ValidationError, match="at least one pre-treatment feature"):
        cupac_adjust(frame, outcome="revenue", features=[])
    frame["post_sessions"] = 1.0
    with pytest.raises(ValidationError, match="must be pre-treatment"):
        cupac_adjust(frame, outcome="revenue", features=["post_sessions"])


# --- Power ------------------------------------------------------------------------


def test_power_functions_validate_and_handle_degenerate_variance():
    from experimentiq.design.power import power_binary, power_continuous, power_curve_binary

    with pytest.raises(ValidationError, match="sample sizes must be positive"):
        power_binary(0.1, 0.12, 0, 100)
    with pytest.raises(ValidationError, match="sample sizes must be positive"):
        power_continuous(1.0, 2.0, 0, 100)
    # Zero variance: power is 1 for a real difference and alpha under the null.
    assert power_binary(0.0, 0.0, 100, 100)["power"] == pytest.approx(0.05)
    assert power_continuous(1.0, 0.0, 100, 100)["power"] == 1.0
    curve = power_curve_binary(0.1, 2000, 2000)
    assert [row["mde_absolute"] for row in curve][:2] == [0.0, 0.001]
    assert curve[0]["power"] == pytest.approx(0.05, abs=1e-6)
    assert curve[-1]["power"] > curve[10]["power"]
