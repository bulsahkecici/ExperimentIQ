"""BUG-009: covariates must precede treatment, and one-armed groups have no effect estimate."""

import numpy as np
import pandas as pd
import pytest

from experimentiq.causal.evaluation import (
    auuc,
    calibration_table,
    policy_value,
    qini_curve,
    uplift_curve,
)
from experimentiq.causal.learners import estimate_cate, estimate_doubly_robust
from experimentiq.exceptions import ValidationError
from experimentiq.pipeline import analyze_experiment
from experimentiq.simulation.generator import generate_experiment
from experimentiq.variance_reduction.cupac import cupac_adjust
from experimentiq.variance_reduction.cuped import cuped_adjust
from experimentiq.variance_reduction.regression import regression_adjust


def _frame(n: int = 1200, share: float = 0.5, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    treated = (rng.random(n) < share).astype(int)
    age, visits = rng.normal(0, 1, n), rng.normal(0, 1, n)
    y = age + treated * (0.5 + 0.5 * visits) + rng.normal(0, 1, n)
    return pd.DataFrame(
        {
            "y": y,
            "treated": treated,
            "variant": np.where(treated, "treatment", "control"),
            "age": age,
            "visits": visits,
            "y_copy": 3 * y + 1,
            "arm_code": treated * 7.0 + 2,
            "converted": (y > 0).astype(int),
            "assigned_on": pd.Timestamp("2026-02-01"),
            "age_on": pd.Timestamp("2026-01-15"),
            "late_on": pd.Timestamp("2026-02-03"),
        }
    )


ESTIMATORS = {
    "cate": lambda f, x: estimate_cate(f, "y", "treated", x),
    "doubly robust": lambda f, x: estimate_doubly_robust(f, "y", "treated", x),
    "cupac": lambda f, x: cupac_adjust(f, "y", x),
    "regression": lambda f, x: regression_adjust(f, "y", x),
}


@pytest.mark.parametrize("name", ESTIMATORS)
@pytest.mark.parametrize(
    ("features", "message"),
    [
        (["age", "y"], "outcome"),
        (["age", "treated"], "treatment"),
        (["age", "variant"], "treatment"),
        (["age", "arm_code"], "treatment"),
        (["age", "y_copy"], "outcome"),
        (["age", "converted"], "after treatment"),
        (["age", "post_visits"], "pre-treatment"),
        (["age", "age"], "more than once"),
    ],
    ids=lambda v: v[-1] if isinstance(v, list) else "",
)
def test_leaking_features_are_rejected(name, features, message):
    frame = _frame()
    frame["post_visits"] = frame["visits"]
    with pytest.raises(ValidationError, match=message):
        ESTIMATORS[name](frame, features)


@pytest.mark.parametrize("covariate", ["variant", "arm_code", "y_copy", "converted"])
def test_cuped_rejects_leaking_covariates(covariate):
    with pytest.raises(ValidationError):
        cuped_adjust(_frame(), outcome="y", covariate=covariate)


def test_measurement_time_is_checked_when_known():
    frame = _frame()
    times = {"age": "age_on", "visits": "late_on"}
    with pytest.raises(ValidationError, match="'visits' was measured after assignment"):
        estimate_cate(
            frame, "y", "treated", ["age", "visits"], measured_at=times, assigned_at="assigned_on"
        )
    result = estimate_cate(
        frame, "y", "treated", ["age"], measured_at={"age": "age_on"}, assigned_at="assigned_on"
    )
    assert result["covariates"]["timing"] == "verified"
    assert estimate_cate(frame, "y", "treated", ["age"])["covariates"]["timing"] == "not verified"


def test_a_shifted_covariate_is_reported():
    """The engine cannot see when a column was measured, but treatment moved this one."""
    frame = _frame()
    frame["score"] = frame["visits"] + 0.6 * frame["treated"]
    result = estimate_cate(frame, "y", "treated", ["age", "score"])
    assert result["covariates"]["unbalanced"] == ["score"]
    assert any("score" in w for w in result["warnings"])


def test_known_assignment_probability_is_used():
    frame = _frame(6000, share=0.2)
    known = estimate_doubly_robust(frame, "y", "treated", ["age", "visits"], propensity=0.2)
    assert known["propensity"] == {"source": "known", "value": 0.2}
    assert known["ci"][0] < 0.5 < known["ci"][1]
    wrong = estimate_doubly_robust(frame, "y", "treated", ["age", "visits"], propensity=0.8)
    assert wrong["ate"] != known["ate"]
    for value in (0, 1, 1.2, float("nan")):
        with pytest.raises(ValidationError, match="between 0 and 1"):
            estimate_doubly_robust(frame, "y", "treated", ["age"], propensity=value)


def test_missing_overlap_is_reported():
    rng = np.random.default_rng(1)
    frame = _frame(3000)
    frame["treated"] = rng.binomial(1, 1 / (1 + np.exp(-4 * frame["age"])))
    frame["variant"] = np.where(frame["treated"], "treatment", "control")
    weak = estimate_doubly_robust(frame, "y", "treated", ["age"])
    assert weak["overlap"]["share_outside"] > 0.2
    assert any("overlap" in w for w in weak["warnings"])
    good = estimate_doubly_robust(_frame(), "y", "treated", ["age"])
    assert good["overlap"]["share_outside"] == 0


def test_treatment_must_be_zero_or_one():
    frame = _frame()
    frame["treated"] += 1
    with pytest.raises(ValidationError, match="0 .control. and 1"):
        estimate_cate(frame, "y", "treated", ["age"])


def test_holdout_needs_both_arms():
    frame = _frame(300)
    frame["treated"] = (np.arange(300) >= 3).astype(int)
    with pytest.raises(ValidationError, match="both arms"):
        estimate_cate(frame, "y", "treated", ["age"])


def test_holdout_is_independent_of_the_seed_that_made_the_data():
    """Data and split drew from the same stream: the holdout was 100% treated."""
    frame = generate_experiment(n_users=2000, scenario="positive", seed=42)
    frame["treated"] = (frame["variant"] == "treatment").astype(int)
    result = estimate_cate(frame, "converted", "treated", ["pre_experiment_revenue"], seed=42)
    assert np.mean(result["w_test"]) == pytest.approx(frame["treated"].mean(), abs=0.002)
    assert result["n_test"] == pytest.approx(600, abs=2)


def test_one_armed_groups_have_no_estimate():
    y = np.array([5.0, 6, 7, 8, 1, 2, 3, 4])
    w = np.array([1, 1, 1, 1, 0, 1, 0, 1])
    score = np.arange(8, 0, -1.0)
    curve = uplift_curve(y, w, score, n_bins=2)
    assert curve[0]["uplift"] is None and curve[0]["ci_low"] is None
    assert curve[1]["uplift"] == pytest.approx(y[w == 1].mean() - y[w == 0].mean())
    assert curve[0]["n_t"] == 4 and curve[0]["n_c"] == 0
    assert auuc(curve) is None
    assert qini_curve(y, w, score, n_bins=2)[0]["qini"] is None
    bins = calibration_table(y, w, score, n_bins=2)
    assert [row["realized"] is None for row in bins] == [False, True]
    with pytest.raises(ValidationError, match="both arms"):
        policy_value(y, np.ones(8, int), score)


def test_evaluation_intervals_cover():
    """95% intervals of the policy gain and of the total uplift, 400 repetitions."""
    rng = np.random.default_rng(3)
    runs, hits = 400, {"uplift": 0, "gain": 0, "calibration": 0}
    for _ in range(runs):
        x = rng.normal(0, 1, 600)
        w = rng.binomial(1, 0.4, 600)
        y = 2 + x + w * x + rng.normal(0, 1, 600)  # effect x, zero on average
        last = uplift_curve(y, w, x)[-1]
        hits["uplift"] += last["ci_low"] <= 0 <= last["ci_high"]
        policy = policy_value(y, w, x, propensity=0.4)
        gain = policy["gain_over_treat_none"]
        # E[x; x > 0] = 1 / sqrt(2 pi)
        hits["gain"] += gain["ci_low"] <= 1 / np.sqrt(2 * np.pi) <= gain["ci_high"]
        top = calibration_table(y, w, x, n_bins=2)[1]
        # E[x | x > 0] = 2 / sqrt(2 pi)
        hits["calibration"] += top["ci_low"] <= 2 / np.sqrt(2 * np.pi) <= top["ci_high"]
    # Three Monte Carlo standard errors below 95%, and not wildly conservative.
    for name, count in hits.items():
        assert 0.917 <= count / runs <= 0.985, name


def test_pipeline_uses_the_design_and_marks_the_result_exploratory():
    frame = _frame(2000, share=0.3).rename(columns={"age": "pre_experiment_revenue"})
    frame["user_id"] = np.arange(len(frame))
    plan = {"primary_metric": "y", "metric_type": "continuous"}
    allocation = {"control": 0.7, "treatment": 0.3}
    causal = analyze_experiment(frame, experiment=plan, expected_allocation=allocation)["analysis"][
        "causal"
    ]
    assert causal["claim_type"] == "exploratory"
    assert causal["doubly_robust"]["propensity"] == {"source": "known", "value": 0.3}
    assert causal["cate"]["covariates"]["timing"] == "not verified"


def test_a_p_value_of_zero_is_not_replaced():
    """A covariate that separates the arms completely gave p = 0, which was read as 1."""
    n = 400
    frame = pd.DataFrame(
        {
            "variant": ["control", "treatment"] * (n // 2),
            "y": np.random.default_rng(0).normal(0, 1, n),
            "x": np.tile([0.0, 1000.0], n // 2) + np.random.default_rng(1).normal(0, 1e-3, n),
        }
    )
    result = cuped_adjust(frame, outcome="y", covariate="x")
    assert result["covariate_balance_p_value"] == 0
    assert result["warning"]
