import pytest

from experimentiq.bayesian.binary import beta_binomial_ab
from experimentiq.business.impact import estimate_impact
from experimentiq.causal.learners import estimate_cate, estimate_doubly_robust
from experimentiq.decision.engine import DecisionPolicy, decide
from experimentiq.multiple_testing.corrections import benjamini_hochberg, bonferroni, holm
from experimentiq.reporting.export import build_report, export_report
from experimentiq.sequential.monitor import sequential_monitor
from experimentiq.sequential.obrien_fleming import lan_demets_obf_bounds
from experimentiq.simulation.generator import generate_cuped_data, generate_experiment
from experimentiq.variance_reduction.cuped import cuped_adjust


def test_bayesian_probability_moves_with_data():
    weak = beta_binomial_ab(10, 100, 12, 100, n_draws=4000, seed=1)
    strong = beta_binomial_ab(10, 100, 30, 100, n_draws=4000, seed=1)
    assert strong["probability_of_superiority"] > weak["probability_of_superiority"]
    assert "p-value" in strong["interpretation_note"]


def test_cuped_reduces_variance_when_correlated():
    data = generate_cuped_data(n=1500, rho=0.7, effect=0.2, seed=5)
    result = cuped_adjust(data, outcome="revenue", covariate="pre_experiment_revenue")
    assert result["variance_reduction"] > 0.2
    assert abs(result["adjusted"]["estimate"] - 0.2) < 0.2


def test_obf_spends_less_early():
    bounds = lan_demets_obf_bounds([0.25, 0.5, 0.75, 1.0], alpha=0.05)
    assert bounds["z_boundaries"][0] > bounds["z_boundaries"][-1]
    assert bounds["alpha_spent_cumulative"][-1] == pytest.approx(0.05)


def test_sequential_monitor_returns_boundary_fields():
    result = sequential_monitor(
        [
            {
                "n_control": 200,
                "n_treatment": 200,
                "conversions_control": 20,
                "conversions_treatment": 22,
            },
            {
                "n_control": 400,
                "n_treatment": 400,
                "conversions_control": 40,
                "conversions_treatment": 55,
            },
        ],
        planned_n_total=800,
    )
    assert "z_boundary" in result["interim_looks"][0]
    assert result["planned_maximum_sample_size"] == 800


def test_multiple_testing_orders():
    p = [0.001, 0.02, 0.04, 0.20]
    bonf = bonferroni(p)
    holm_res = holm(p)
    bh = benjamini_hochberg(p)
    assert bonf["results"][0]["reject"] is True
    assert holm_res["error_rate"] == "FWER"
    assert bh["error_rate"] == "FDR"


def test_decision_blocks_invalid_and_does_not_ship_on_p_only():
    invalid = decide(
        quality={
            "blocks_decision": True,
            "blocking_checks": ["sample_ratio_mismatch"],
            "passed": False,
        },
        frequentist={"p_value": 0.001, "estimate": 0.05, "ci": {"low": 0.02, "high": 0.08}},
        bayesian=None,
        guardrails=[],
        planned_sample_size=100,
        observed_sample_size=100,
    )
    assert invalid.label.value == "INVALID_EXPERIMENT"
    weak = decide(
        quality={"blocks_decision": False, "passed": True},
        frequentist={"p_value": 0.01, "estimate": 0.001, "ci": {"low": 0.0001, "high": 0.002}},
        bayesian={"expected_loss_ship": 0.0},
        guardrails=[],
        planned_sample_size=100,
        observed_sample_size=100,
        policy=DecisionPolicy(minimum_practical_effect=0.01),
    )
    assert weak.label.value != "SHIP"


def test_impact_interval_and_report_export():
    impact = estimate_impact(0.02, 0.01, 0.03, monthly_users=10000, revenue_per_conversion=20)
    assert impact["best"]["incremental_revenue"] > impact["worst"]["incremental_revenue"]
    report = build_report(
        experiment={"name": "demo", "hypothesis": "h"},
        quality={"passed": True},
        analysis={"frequentist": {"estimate": 0.02, "p_value": 0.01}, "methodology": {}},
        decision={"label": "INCONCLUSIVE", "explanation": "demo"},
        impact=impact,
        seed=42,
        data_version="v1",
    )
    md = export_report(report, "markdown")
    pdf = export_report(report, "pdf")
    assert "Engine" in md
    assert isinstance(pdf, bytes) and pdf.startswith(b"%PDF")


def test_causal_learners_run_on_synthetic_hte():
    frame = generate_experiment(n_users=400, scenario="hte", seed=9)
    frame["treatment"] = (frame["variant"] != "control").astype(int)
    cate = estimate_cate(
        frame,
        outcome="converted",
        treatment_col="treatment",
        features=["pre_experiment_revenue", "pre_experiment_sessions"],
        method="t_learner",
        seed=9,
    )
    dr = estimate_doubly_robust(
        frame,
        outcome="converted",
        treatment_col="treatment",
        features=["pre_experiment_revenue", "pre_experiment_sessions"],
    )
    assert cate["n_test"] > 0
    assert "ate" in dr
