"""BUG-001: normal approximations must not decide small or rare-event experiments."""

import math

import numpy as np
import pandas as pd
import pytest
from scipy.optimize import minimize_scalar
from scipy.stats import binom, fisher_exact, norm
from statsmodels.stats.proportion import confint_proportions_2indep

from experimentiq.decision.engine import DecisionPolicy, decide
from experimentiq.frequentist.proportions import two_proportion_ztest
from experimentiq.pipeline import analyze_experiment


def _score_reference(x_c, n_c, x_t, n_t, difference):
    """The score test from a numerical maximum-likelihood fit, independent of the engine."""
    lowest, highest = max(0.0, -difference) + 1e-12, min(1.0, 1.0 - difference) - 1e-12

    def negative_log_likelihood(p):
        q = p + difference
        return -(
            x_c * np.log(p) + (n_c - x_c) * np.log(1 - p)
            + x_t * np.log(q) + (n_t - x_t) * np.log(1 - q)
        )  # fmt: skip

    p = minimize_scalar(
        negative_log_likelihood, bounds=(lowest, highest), method="bounded",
        options={"xatol": 1e-12},
    ).x  # fmt: skip
    q = p + difference
    se = np.sqrt(p * (1 - p) / n_c + q * (1 - q) / n_t)
    return (x_t / n_t - x_c / n_c - difference) / se


def _flags(events: int, n: int) -> list[int]:
    return [1] * events + [0] * (n - events)


def _analyze(control: list, treatment: list, metric_type: str = "binary", **plan) -> dict:
    frame = pd.DataFrame(
        {
            "user_id": range(len(control) + len(treatment)),
            "variant": ["control"] * len(control) + ["treatment"] * len(treatment),
            "outcome": [*control, *treatment],
        }
    )
    allocation = {"control": len(control), "treatment": len(treatment)}
    return analyze_experiment(
        frame,
        experiment={
            "primary_metric": "outcome",
            "metric_type": metric_type,
            "preregistered": True,
            "planned_sample_size": len(frame),
            "minimum_practical_effect": 0.10,
            "expected_allocation": allocation,
            **plan,
        },
    )


def test_two_users_per_arm_cannot_ship():
    result = _analyze([0, 0], [1, 1])
    test = result["analysis"]["frequentist"]
    assert result["decision"]["label"] != "SHIP"
    assert test["p_value"] == pytest.approx(1 / 3)
    assert test["ci"]["low"] < 0 < test["ci"]["high"]


@pytest.mark.parametrize("outcome", [0, 1])
def test_identical_degenerate_arms_carry_no_evidence(outcome):
    result = _analyze([outcome] * 3, [outcome] * 3)
    test = result["analysis"]["frequentist"]
    assert result["decision"]["label"] != "SHIP"
    assert test["p_value"] == 1.0
    assert test["estimate"] == 0
    assert test["ci"]["low"] < 0 < test["ci"]["high"]


@pytest.mark.parametrize(
    ("control", "treatment"),
    [
        ((0, 300), (6, 300)),  # rare
        ((1, 5000), (8, 5000)),  # rare, large arms
        ((0, 20), (3, 200)),  # unequal arms
        ((0, 1000), (0, 1000)),  # no conversions
        ((5, 5), (4, 4)),  # only conversions
    ],
)
def test_rare_events_use_an_exact_test(control, treatment):
    result = _analyze(_flags(*control), _flags(*treatment), minimum_practical_effect=0.0001)
    test = result["analysis"]["frequentist"]
    table = [[k, n - k] for k, n in (treatment, control)]
    assert test["method"] == "fisher_exact"
    assert test["estimand"] == "difference_in_conversion_rates"
    assert test["p_value"] == pytest.approx(fisher_exact(table)[1])
    assert -1 <= test["ci"]["low"] < test["ci"]["high"] <= 1
    assert result["decision"]["label"] != "SHIP"


def test_expected_counts_decide_the_method_not_observed_counts():
    # 0 of 300 observed, but 6 conversions are expected per arm under the null.
    zero_observed = _analyze(_flags(0, 300), _flags(12, 300))["analysis"]["frequentist"]
    assert zero_observed["method"] == "two_proportion_ztest"
    assert zero_observed["extras"]["min_expected_count"] == pytest.approx(6)
    # 5 conversions observed in each arm of the table, 3.3 expected in the small one.
    unequal = two_proportion_ztest(np.array(_flags(5, 20)), np.array(_flags(5, 40)))
    assert unequal.extras["min_expected_count"] == pytest.approx(10 / 60 * 20)
    assert unequal.extras["valid_approximation"] is False
    assert any("expected" in w.lower() for w in unequal.warnings)


@pytest.mark.parametrize(
    ("control", "treatment"),
    [((100, 1000), (130, 1000)), ((0, 300), (12, 300)), ((30, 200), (90, 400))],
)
def test_interval_is_the_inverted_test(control, treatment):
    test = _analyze(_flags(*control), _flags(*treatment))["analysis"]["frequentist"]
    counts = (*control, *treatment)
    p_value = 2 * norm.sf(abs(_score_reference(*counts, 0.0)))
    assert test["p_value"] == pytest.approx(p_value, rel=1e-5)
    # Each bound is the difference that a two-sided 5% test just fails to reject.
    assert _score_reference(*counts, test["ci"]["low"]) == pytest.approx(1.959964, abs=1e-4)
    assert _score_reference(*counts, test["ci"]["high"]) == pytest.approx(-1.959964, abs=1e-4)
    assert (test["p_value"] < 0.05) == (not test["ci"]["low"] <= 0 <= test["ci"]["high"])


def test_interval_is_close_to_statsmodels():
    test = _analyze(_flags(100, 1000), _flags(130, 1000))["analysis"]["frequentist"]
    low, high = confint_proportions_2indep(130, 1000, 100, 1000, method="score", correction=False)
    assert test["ci"]["low"] == pytest.approx(low, abs=2e-4)
    assert test["ci"]["high"] == pytest.approx(high, abs=2e-4)


@pytest.mark.parametrize(("n_c", "n_t"), [(4, 4), (12, 12), (8, 24), (30, 30)])
def test_exact_error_rate_and_coverage(n_c, n_t):
    """Sum over every possible table, so there is no simulation error."""
    from experimentiq.frequentist.proportions import two_proportion_test_counts

    results = [
        [two_proportion_test_counts(x, n_c, y, n_t) for y in range(n_t + 1)] for x in range(n_c + 1)
    ]
    reject = np.array([[r.p_value < 0.05 for r in row] for row in results])
    low = np.array([[r.ci.low for r in row] for row in results])
    high = np.array([[r.ci.high for r in row] for row in results])
    estimate = np.array([[r.estimate for r in row] for row in results])
    assert np.isfinite(low).all() and np.isfinite(high).all()
    assert (low <= estimate + 1e-9).all() and (estimate <= high + 1e-9).all()

    def weights(p_c, p_t):
        return np.outer(
            binom.pmf(np.arange(n_c + 1), n_c, p_c), binom.pmf(np.arange(n_t + 1), n_t, p_t)
        )

    for p in (0.01, 0.05, 0.2, 0.5, 0.9, 0.99):
        assert (weights(p, p) * reject).sum() < 0.06
        for delta in (0.0, 0.1, 0.3):
            if p + delta < 1:
                covered = (low <= delta + 1e-12) & (delta <= high + 1e-12)
                assert (weights(p, p + delta) * covered).sum() > 0.93


def test_one_sided_small_sample_is_exact_in_the_planned_direction():
    test = _analyze([0] * 6, [1, 1, 1, 0, 0, 0], alternative="greater")["analysis"]["frequentist"]
    assert test["p_value"] == pytest.approx(
        fisher_exact([[3, 3], [0, 6]], alternative="greater")[1]
    )
    assert test["ci"]["level"] == pytest.approx(0.90)


def test_unverified_approximation_blocks_a_ship():
    """The same rule for evidence that reaches the decision engine directly."""
    test = two_proportion_ztest(np.array([0, 0]), np.array([1, 1])).to_dict()
    test["ci"] = {"low": 0.4, "high": 1.2}  # leaves only the approximation to object to
    decision = decide(
        quality={"passed": True, "blocks_decision": False},
        frequentist=test,
        bayesian=None,
        guardrails=[],
        planned_sample_size=4,
        observed_sample_size=4,
        policy=DecisionPolicy(minimum_practical_effect=0.1),
        preregistered=True,
    )
    assert decision.label.value == "INCONCLUSIVE"
    assert "NORMAL_APPROXIMATION_NOT_VALID" in decision.reason_codes


@pytest.mark.parametrize(
    ("control", "treatment"),
    [([1.0, 1.0], [2.0, 2.0]), ([1.0, 1.1, 0.9], [2.0, 2.1, 1.9])],
)
def test_a_handful_of_continuous_values_cannot_ship(control, treatment):
    result = _analyze(control, treatment, metric_type="continuous")
    assert result["decision"]["label"] != "SHIP"


def test_interim_look_with_too_few_conversions_does_not_stop():
    result = _analyze(
        _flags(0, 20),
        _flags(4, 20),
        stopping_rule="obrien_fleming",
        planned_sample_size=41,
        minimum_practical_effect=0.01,
    )
    look = result["analysis"]["sequential"]["interim_looks"][0]
    assert look["status"] == "continue"
    assert look["valid_approximation"] is False
    assert result["decision"]["label"] == "CONTINUE_EXPERIMENT"


def test_a_clear_effect_in_a_real_sample_still_ships():
    result = _analyze(_flags(100, 1000), _flags(200, 1000), minimum_practical_effect=0.02)
    assert result["decision"]["label"] == "SHIP"
    assert math.isfinite(result["analysis"]["frequentist"]["statistic"])
