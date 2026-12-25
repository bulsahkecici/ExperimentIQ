"""BUG-012, found by the simulation study: skewed metrics with arms of different size.

With 1,800 users in one arm and 200 in the other, the t-test on skewed revenue rejected a
true null in 14% of the experiments, almost always in the direction of the small arm.
"""

import numpy as np
import pandas as pd
import pytest

from experimentiq.decision.engine import DecisionPolicy, decide
from experimentiq.decision.guardrails import evaluate_guardrails
from experimentiq.frequentist.continuous import welch_ttest
from experimentiq.frequentist.proportions import two_proportion_test_counts
from experimentiq.frequentist.ratio import delta_method_ratio
from experimentiq.pipeline import analyze_experiment


def _spending(rng: np.random.Generator, n: int) -> np.ndarray:
    return rng.binomial(1, 0.1, n) * rng.lognormal(3, 1.4, n)


def _experiment(rng: np.random.Generator, n_control: int, n_treatment: int) -> pd.DataFrame:
    n = n_control + n_treatment
    return pd.DataFrame(
        {
            "user_id": np.arange(n),
            "variant": np.repeat(["control", "treatment"], [n_control, n_treatment]),
            "revenue": _spending(rng, n),
        }
    )


def test_a_small_control_group_does_not_create_winners():
    """400 A/A experiments; before the fix about 54 of them ended in SHIP."""
    rng = np.random.default_rng(1)
    plan = {
        "primary_metric": "revenue",
        "metric_type": "revenue",
        "planned_sample_size": 2000,
        "minimum_practical_effect": 0.0,
        "preregistered": True,
        "expected_allocation": {"control": 0.1, "treatment": 0.9},
    }
    labels = [
        analyze_experiment(_experiment(rng, 200, 1800), experiment=plan)["decision"]["label"]
        for _ in range(400)
    ]
    # 2.5% plus three Monte Carlo standard errors
    assert labels.count("SHIP") <= 20


def test_the_interval_covers_when_the_arms_are_unequal():
    rng = np.random.default_rng(2)
    covered = 0
    for _ in range(400):
        ci = welch_ttest(_spending(rng, 1800), _spending(rng, 200), exact_if_skewed=True).ci
        covered += ci.low <= 0 <= ci.high
    assert covered >= 367  # 95% minus three Monte Carlo standard errors


def test_the_ordinary_t_test_is_kept_where_it_works():
    rng = np.random.default_rng(3)
    equal = welch_ttest(_spending(rng, 1000), _spending(rng, 1000), exact_if_skewed=True)
    assert equal.method == "welch_ttest"  # skewness cancels between equal arms
    symmetric = welch_ttest(rng.normal(size=1800), rng.normal(size=200), exact_if_skewed=True)
    assert symmetric.method == "welch_ttest"
    skewed = welch_ttest(_spending(rng, 1800), _spending(rng, 200), exact_if_skewed=True)
    assert skewed.method == "studentized_permutation"


@pytest.mark.parametrize("alternative", ["two-sided", "greater", "less"])
def test_p_value_and_interval_agree(alternative):
    rng = np.random.default_rng(4)
    for shift in (0.0, 4.0, 8.0, 12.0, -3.0):
        c, t = _spending(rng, 1800), _spending(rng, 200) + shift
        result = welch_ttest(c, t, alternative=alternative, exact_if_skewed=True)
        excludes = {
            "two-sided": result.ci.low > 0 or result.ci.high < 0,
            "greater": result.ci.low > 0,
            "less": result.ci.high < 0,
        }[alternative]
        assert excludes == (result.p_value <= 0.05)
        assert result.ci.low <= result.estimate <= result.ci.high


def test_the_result_is_reproducible():
    rng = np.random.default_rng(5)
    c, t = _spending(rng, 1800), _spending(rng, 200)
    first = welch_ttest(c, t, exact_if_skewed=True).to_dict()
    assert first == welch_ttest(c, t, exact_if_skewed=True).to_dict()


def test_a_cost_guardrail_with_a_small_control_group():
    """Truth: cost is worse by exactly the margin, so 5% may pass and 5% may show harm."""
    rng = np.random.default_rng(6)
    spec = [{"metric": "revenue", "margin": 0.0, "higher_is_better": False}]
    passed = harm = 0
    for _ in range(400):
        row = evaluate_guardrails(_experiment(rng, 1800, 200), spec)[0]
        passed += row["non_inferior"]
        harm += row["harm"]
    assert passed <= 33 and harm <= 33  # 5% plus three standard errors


def test_rates_with_unequal_arms_use_the_exact_test_in_time():
    """10 expected conversions are enough for equal arms, not for 1,800 against 200."""
    unequal = two_proportion_test_counts(90, 1800, 10, 200)
    assert unequal.method == "fisher_exact"
    assert two_proportion_test_counts(10, 200, 11, 200).method != "fisher_exact"
    assert two_proportion_test_counts(900, 18000, 100, 2000).method != "fisher_exact"


def test_a_skewed_ratio_metric_cannot_ship():
    rng = np.random.default_rng(7)
    ones = np.ones(2000)
    skewed = delta_method_ratio(_spending(rng, 1800), ones[:1800], _spending(rng, 200), ones[:200])
    assert skewed.extras["valid_approximation"] is False
    equal = delta_method_ratio(_spending(rng, 1000), ones[:1000], _spending(rng, 1000), ones[:1000])
    assert equal.extras["valid_approximation"] is True


def test_an_unreliable_test_is_not_evidence_of_harm():
    evidence = {
        "p_value": 0.01,
        "estimate": -2.0,
        "ci": {"low": -3.0, "high": -1.0},
        "extras": {"valid_approximation": False},
    }
    decision = decide(
        quality={"blocks_decision": False},
        frequentist=evidence,
        bayesian=None,
        guardrails=[],
        planned_sample_size=100,
        observed_sample_size=100,
        policy=DecisionPolicy(minimum_practical_effect=0.1),
        preregistered=True,
    )
    assert decision.label.value == "INCONCLUSIVE"
    assert "NORMAL_APPROXIMATION_NOT_VALID" in decision.reason_codes


def test_a_level_beyond_the_permutation_test_gives_no_decision():
    rng = np.random.default_rng(8)
    plan = {
        "primary_metric": "revenue",
        "metric_type": "revenue",
        "planned_sample_size": 2000,
        "minimum_practical_effect": 0.0,
        "alpha": 0.001,
        "preregistered": True,
        "expected_allocation": {"control": 0.1, "treatment": 0.9},
    }
    decision = analyze_experiment(_experiment(rng, 200, 1800), experiment=plan)["decision"]
    assert decision["label"] == "INCONCLUSIVE"
    assert "NORMAL_APPROXIMATION_NOT_VALID" in decision["reason_codes"]


def test_a_look_with_unequal_arms_uses_the_exact_interval():
    """24 of 200 against 90 of 1,800: enough events for the old rule, but too skewed."""
    frame = pd.DataFrame(
        {
            "user_id": np.arange(2000),
            "variant": np.repeat(["control", "treatment"], [1800, 200]),
            "converted": np.repeat([1, 0, 1, 0], [90, 1710, 24, 176]),
        }
    )
    plan = {
        "primary_metric": "converted",
        "metric_type": "binary",
        "planned_sample_size": 4000,
        "minimum_practical_effect": 0.0,
        "preregistered": True,
        "stopping_rule": "obrien_fleming",
        "information_fractions": [0.5, 1.0],
        "expected_allocation": {"control": 0.9, "treatment": 0.1},
    }
    analysis = analyze_experiment(frame, experiment=plan)["analysis"]
    nominal = analysis["sequential"]["bounds"]["nominal_p_boundaries"][-1]
    exact = two_proportion_test_counts(90, 1800, 24, 200, alpha=nominal)
    assert exact.method == "fisher_exact"
    assert analysis["frequentist"]["ci"]["low"] == pytest.approx(exact.ci.low)
    assert analysis["frequentist"]["ci"]["high"] == pytest.approx(exact.ci.high)
