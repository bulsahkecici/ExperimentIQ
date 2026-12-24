import numpy as np
import pandas as pd
import pytest

from experimentiq.bayesian.continuous import bayesian_bootstrap_means, revenue_model
from experimentiq.causal.evaluation import (
    auuc,
    calibration_table,
    policy_value,
    qini_curve,
    uplift_curve,
)
from experimentiq.causal.learners import estimate_cate
from experimentiq.cli import main
from experimentiq.data_quality.schema import apply_mapping, infer_mapping, load_table
from experimentiq.design.power import power_continuous, power_curve_binary
from experimentiq.design.sample_size import mde_from_sample_size_binary, sample_size_ratio
from experimentiq.exceptions import ValidationError
from experimentiq.frequentist.bootstrap import cluster_bootstrap_ci
from experimentiq.multiple_testing.corrections import hierarchical_testing
from experimentiq.randomization.assignment import assign_units
from experimentiq.reporting.export import build_report, export_report
from experimentiq.simulation.generator import generate_experiment
from experimentiq.simulation.monte_carlo import run_aa_type_i, run_cuped
from experimentiq.variance_reduction.cupac import cupac_adjust
from experimentiq.variance_reduction.cuped import cuped_adjust
from experimentiq.variance_reduction.regression import regression_adjust, stratified_estimate


def test_ratio_sample_size_and_mde_inverse():
    result = sample_size_ratio(0.2, 1.0, 1.0, 5.0, 0.1, mde_absolute=0.02)
    assert result["n_total"] > 0
    mde = mde_from_sample_size_binary(0.1, 1000, 1000)
    assert mde > 0


def test_power_helpers():
    assert power_continuous(0.3, 1.0, 50, 50)["power"] > 0
    curve = power_curve_binary(0.1, 500, 500, mde_grid=[0.0, 0.02, 0.04])
    assert curve[-1]["power"] >= curve[0]["power"]


def test_assignment_and_schema(tmp_path):
    frame = generate_experiment(n_users=30, seed=1)
    path = tmp_path / "demo.csv"
    frame.to_csv(path, index=False)
    loaded = load_table(path)
    mapped = apply_mapping(loaded)
    assert len(mapped) == 30
    mapping = infer_mapping(list(loaded.columns))
    assert mapping["user_id"] == "user_id"
    assigned = assign_units(
        ["a", "b", "c"], "exp", ["control", "treatment"], strata={"a": "m", "b": "m", "c": "d"}
    )
    assert set(assigned["variant"]).issubset({"control", "treatment"})


def test_cluster_bootstrap_and_bayes_continuous():
    frame = generate_experiment(n_users=80, scenario="clustered", seed=2)
    result = cluster_bootstrap_ci(
        frame, "cluster_id", "variant", "converted", "control", "treatment", n_boot=40, seed=2
    )
    assert "ci" in result
    rng = np.random.default_rng(0)
    bayes = bayesian_bootstrap_means(
        rng.normal(size=40), rng.normal(0.2, 1, 40), n_draws=200, seed=0
    )
    assert "probability_of_superiority" in bayes
    revenue = revenue_model(
        np.array([0.0, 1.0, 2.0, 0.0]), np.array([0.0, 1.5, 2.5, 3.0]), n_draws=100, seed=1
    )
    assert revenue["model"] == "zero_inflated_revenue_summary"


def test_cuped_rejects_post_treatment_and_regression_runs():
    data = pd.DataFrame(
        {
            "variant": ["control", "treatment"] * 40,
            "revenue": np.linspace(0, 1, 80),
            "pre_experiment_revenue": np.linspace(0, 1, 80) + 0.01,
            "device_type": ["mobile", "desktop"] * 40,
        }
    )
    with pytest.raises(ValidationError):
        cuped_adjust(data, outcome="revenue", covariate="revenue")
    adj = regression_adjust(data, "revenue", ["pre_experiment_revenue"])
    strat = stratified_estimate(data, "revenue", "device_type")
    cupac = cupac_adjust(data, "revenue", ["pre_experiment_revenue"], n_folds=2)
    assert "estimate" in adj and "estimate" in strat and "variance_reduction" in cupac


def test_other_learners_and_evaluation():
    frame = generate_experiment(n_users=240, scenario="hte", seed=4)
    frame["treatment"] = (frame["variant"] != "control").astype(int)
    for method in ["s_learner", "x_learner", "r_learner"]:
        cate = estimate_cate(
            frame,
            "converted",
            "treatment",
            ["pre_experiment_revenue", "pre_experiment_sessions"],
            method=method,
            seed=4,
        )
        y = np.asarray(cate["y_test"], float)
        w = np.asarray(cate["w_test"], int)
        tau = np.asarray(cate["cate"], float)
        curve = uplift_curve(y, w, tau, n_bins=5)
        qini = qini_curve(y, w, tau, n_bins=5)
        assert auuc(curve) == auuc(curve)
        assert policy_value(y, w, tau)["share_treated_by_policy"] >= 0
        assert isinstance(calibration_table(y, w, tau), list)
        assert qini


def test_hierarchy_reports_and_cli(tmp_path, monkeypatch):
    hier = hierarchical_testing({"primary": 0.01}, {"s1": 0.02, "s2": 0.4})
    assert hier["gate_open"] is True
    report = build_report(
        experiment={"name": "x"},
        quality={},
        analysis={"frequentist": {}, "methodology": {}},
        decision={"label": "INCONCLUSIVE", "explanation": "x"},
        impact=None,
        seed=1,
        data_version="v",
    )
    assert "html" and export_report(report, "html")
    assert export_report(report, "csv")
    assert export_report(report, "json")
    monkeypatch.setattr(
        "sys.argv", ["experimentiq", "sample-size", "--baseline", "0.1", "--mde", "0.02"]
    )
    main()


def test_small_monte_carlo_helpers():
    aa = run_aa_type_i(n_sims=8, n_users=200, seed=1)
    cuped = run_cuped(n_sims=4, seed=1)
    assert 0 <= aa["type_i_error"] <= 1
    assert "mean_variance_reduction" in cuped
