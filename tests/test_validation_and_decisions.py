import numpy as np
import pytest

from experimentiq.decision.engine import DecisionPolicy, decide
from experimentiq.design.duration import estimate_duration
from experimentiq.design.sample_size import sample_size_binary, sample_size_continuous
from experimentiq.exceptions import ValidationError
from experimentiq.frequentist.continuous import permutation_test
from experimentiq.frequentist.equivalence import non_inferiority
from experimentiq.frequentist.proportions import two_proportion_ztest
from experimentiq.randomization.srm import sample_ratio_mismatch
from experimentiq.sequential.monitor import peeking_false_positive_rate, sequential_monitor
from experimentiq.sequential.obrien_fleming import pocock_bounds
from experimentiq.simulation.monte_carlo import run_power, run_validation


def test_design_validation_errors():
    with pytest.raises(ValidationError):
        sample_size_binary(0.1)
    with pytest.raises(ValidationError):
        sample_size_continuous(1.0, std=0, mde_absolute=0.1)
    with pytest.raises(ValidationError):
        estimate_duration(0, 100)


def test_one_sided_and_srm_list_api():
    control = np.array([0] * 80 + [1] * 20)
    treatment = np.array([0] * 70 + [1] * 30)
    greater = two_proportion_ztest(control, treatment, alternative="greater")
    less = two_proportion_ztest(control, treatment, alternative="less")
    assert greater.p_value < less.p_value
    srm = sample_ratio_mismatch([50, 50], [0.5, 0.5])
    assert srm["srm_detected"] is False


def test_decision_paths():
    continue_exp = decide(
        quality={"blocks_decision": False, "passed": True},
        frequentist={"p_value": 0.2, "estimate": 0.0, "ci": {"low": -0.01, "high": 0.01}},
        bayesian=None,
        guardrails=[],
        planned_sample_size=1000,
        observed_sample_size=100,
    )
    assert continue_exp.label.value == "CONTINUE_EXPERIMENT"
    harm = decide(
        quality={"blocks_decision": False, "passed": True},
        frequentist={"p_value": 0.2, "estimate": 0.0, "ci": {"low": -0.01, "high": 0.01}},
        bayesian=None,
        guardrails=[{"harm": True}],
        planned_sample_size=100,
        observed_sample_size=100,
    )
    assert harm.label.value == "STOP_FOR_HARM"
    ship = decide(
        quality={"blocks_decision": False, "passed": True},
        frequentist={"p_value": 0.001, "estimate": 0.03, "ci": {"low": 0.015, "high": 0.045}},
        bayesian={"expected_loss_ship": 0.0001},
        guardrails=[{"non_inferior": True}],
        planned_sample_size=100,
        observed_sample_size=200,
        policy=DecisionPolicy(minimum_practical_effect=0.01),
        economic={"incremental_revenue_base": 10},
        preregistered=True,
    )
    assert ship.label.value == "SHIP"
    negative = decide(
        quality={"blocks_decision": False, "passed": True},
        frequentist={"p_value": 0.001, "estimate": -0.03, "ci": {"low": -0.04, "high": -0.02}},
        bayesian=None,
        guardrails=[],
        planned_sample_size=100,
        observed_sample_size=200,
    )
    assert negative.label.value == "DO_NOT_SHIP"


def test_binary_non_inferiority_and_permutation_median():
    c = np.array([0] * 90 + [1] * 10)
    t = np.array([0] * 88 + [1] * 12)
    result = non_inferiority(c, t, margin=0.05, metric="binary")
    assert result.method == "non_inferiority"
    perm = permutation_test(
        np.arange(10.0), np.arange(10.0) + 1, n_permutations=50, statistic="median_diff"
    )
    assert perm.p_value is not None


def test_sequential_stop_and_peeking_small():
    result = sequential_monitor(
        [
            {
                "n_control": 400,
                "n_treatment": 400,
                "conversions_control": 20,
                "conversions_treatment": 80,
            },
            {
                "n_control": 800,
                "n_treatment": 800,
                "conversions_control": 40,
                "conversions_treatment": 160,
            },
        ],
        planned_n_total=1600,
    )
    assert result["decision"] in {"STOP_EFFICACY", "CONTINUE", "STOP_FUTILITY"}
    peek = peeking_false_positive_rate(n_max=80, looks=4, n_sims=20, seed=1)
    assert peek["repeated_peeking_type_i"] >= 0
    assert pocock_bounds(3)["z_boundary"] > 1.96


def test_validation_quick_small(monkeypatch):
    from experimentiq.simulation import monte_carlo

    power = run_power(n_sims=6, seed=2)
    assert "empirical_power" in power
    monkeypatch.setitem(
        monte_carlo.REPETITIONS,
        "quick",
        {"aa": 20, "aa_users": 400, "power": 6, "cuped": 6, "peeking": 20, "multi_arm": 20},
    )
    result = run_validation(mode="quick", seed=3)
    assert result["multi_arm"]["n_sims"] == 20
    assert 0 <= result["multi_arm"]["fwer_holm"] <= result["multi_arm"]["fwer_unadjusted"]
    with pytest.raises(ValueError, match="mode must be one of"):
        run_validation(mode="huge")
    assert result["repetitions"]["aa"] == 20
    assert "obrien_fleming_type_i" in result["peeking"]
    assert result["mode"] == "quick"
    assert "aa" in result
