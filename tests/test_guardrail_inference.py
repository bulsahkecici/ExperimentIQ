"""BUG-002: guardrails on rates where lower is better."""

import json
import math

import numpy as np
import pandas as pd
import pytest
from scipy.optimize import minimize_scalar
from scipy.stats import norm

from experimentiq.decision.guardrails import evaluate_guardrails
from experimentiq.exceptions import ValidationError
from experimentiq.frequentist.equivalence import non_inferiority, tost_equivalence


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


def _units(control, treatment) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "variant": ["control"] * len(control) + ["treatment"] * len(treatment),
            "m": np.r_[control, treatment].astype(float),
        }
    )


def _flags(events: int, n: int = 1000) -> np.ndarray:
    return np.r_[np.ones(events), np.zeros(n - events)]


def _guardrail(control, treatment, margin=0.02, higher_is_better=False, **spec) -> dict:
    row = {"metric": "m", "margin": margin, "higher_is_better": higher_is_better, **spec}
    return evaluate_guardrails(_units(control, treatment), [row])[0]


def _assert_finite(row: dict) -> None:
    for value in (row["estimate"], row["p_value"], row["ci"]["low"], row["ci"]["high"]):
        assert math.isfinite(value)
    assert 0 <= row["p_value"] <= 1
    assert row["ci"]["low"] <= row["estimate"] <= row["ci"]["high"]
    json.dumps(row, allow_nan=False)


@pytest.mark.parametrize(
    ("name", "control", "treatment", "non_inferior", "harm"),
    [
        ("refund rate 10% to 5%", 100, 50, True, False),
        ("refund rate 5% to 10%", 50, 100, False, True),
        ("churn rate 8% to 4%", 80, 40, True, False),
        ("error rate 1% to 2%", 10, 20, True, False),
        ("equal rates", 50, 50, True, False),
        ("zero events", 0, 0, True, False),
        ("all events", 1000, 1000, True, False),
        ("none to all", 0, 1000, False, True),
    ],
)
def test_lower_is_better_rates(name, control, treatment, non_inferior, harm):
    row = _guardrail(_flags(control), _flags(treatment))
    _assert_finite(row)
    assert row["estimate"] == pytest.approx((treatment - control) / 1000)
    assert (row["non_inferior"], row["harm"]) == (non_inferior, harm)


@pytest.mark.parametrize(("control", "treatment"), [(100, 50), (50, 100), (50, 50), (10, 20)])
def test_binary_guardrail_is_a_score_test_against_the_margin(control, treatment):
    row = _guardrail(_flags(control), _flags(treatment))
    counts = (control, 1000, treatment, 1000)
    # H0: treatment - control >= 0.02, rejected for small values.
    assert row["p_value"] == pytest.approx(norm.cdf(_score_reference(*counts, 0.02)), rel=1e-5)
    assert _score_reference(*counts, row["ci"]["low"]) == pytest.approx(1.644854, abs=1e-4)
    assert _score_reference(*counts, row["ci"]["high"]) == pytest.approx(-1.644854, abs=1e-4)
    assert row["non_inferior"] == (row["ci"]["high"] < 0.02)


def test_the_same_increase_fails_a_tighter_margin():
    """1% to 2% is inside a margin of 2 points (p = 0.04) but not of 1 or 0.5 points."""
    for margin in (0.01, 0.005):
        row = _guardrail(_flags(10), _flags(20), margin=margin)
        assert (row["non_inferior"], row["harm"]) == (False, False)
    row = _guardrail(_flags(100, 10000), _flags(200, 10000), margin=0.005)
    assert (row["non_inferior"], row["harm"]) == (False, True)


def test_direction_is_symmetric():
    """Counting refunds or counting orders kept must give the same verdict."""
    refunds = _guardrail(_flags(70), _flags(60))
    kept = _guardrail(1 - _flags(70), 1 - _flags(60), higher_is_better=True)
    assert refunds["estimate"] == pytest.approx(-kept["estimate"])
    assert refunds["p_value"] == pytest.approx(kept["p_value"])
    assert refunds["ci"]["low"] == pytest.approx(-kept["ci"]["high"])
    assert refunds["non_inferior"] == kept["non_inferior"]


@pytest.mark.parametrize("higher_is_better", [True, False])
@pytest.mark.parametrize("events", [0, 2])
def test_two_users_per_arm_show_nothing(events, higher_is_better):
    row = _guardrail(_flags(events, 2), _flags(events, 2), higher_is_better=higher_is_better)
    _assert_finite(row)
    assert row["non_inferior"] is False
    assert row["harm"] is False


def test_small_sample_guardrail_error_rate_by_enumeration():
    """At a true difference equal to the margin, passing is an error."""
    from scipy.stats import binom

    n, margin = 15, 0.2
    passed = np.array(
        [[_guardrail(_flags(x, n), _flags(y, n), margin)["non_inferior"] for y in range(n + 1)]
         for x in range(n + 1)]
    )  # fmt: skip
    k = np.arange(n + 1)
    for p in (0.0, 0.01, 0.1, 0.4, 0.8):
        weights = np.outer(binom.pmf(k, n, p), binom.pmf(k, n, p + margin))
        assert (weights * passed).sum() < 0.07


def test_text_direction_is_understood():
    row = _guardrail(_flags(50), _flags(100), higher_is_better="false")
    assert row["harm"] is True


def test_binary_input_is_validated():
    with pytest.raises(ValidationError, match="0/1"):
        non_inferiority(-_flags(10), -_flags(5), margin=0.02, metric="binary")
    with pytest.raises(ValidationError, match="0/1"):
        tost_equivalence(_flags(10) * 2, _flags(5), margin=0.02, metric="binary")


@pytest.mark.parametrize("bad", [np.inf, -np.inf])
def test_infinite_values_fail_the_guardrail(bad):
    values = np.arange(100, dtype=float)
    row = _guardrail(values, np.r_[values[:-1], bad], margin=5)
    assert row["non_inferior"] is False
    assert "infinite" in row["error"]


def test_equivalence_of_rates_needs_a_sample():
    assert tost_equivalence(np.zeros(2), np.zeros(2), 0.02, metric="binary").extras[
        "equivalent"
    ] is False  # fmt: skip
    assert tost_equivalence(np.zeros(2000), np.zeros(2000), 0.02, metric="binary").extras[
        "equivalent"
    ] is True  # fmt: skip


def test_continuous_guardrail_is_unchanged():
    """Welch reference values computed with SciPy."""
    from scipy.stats import ttest_ind

    rng = np.random.default_rng(3)
    control, treatment = rng.normal(200, 30, 400), rng.normal(198, 40, 500)
    row = _guardrail(control, treatment, margin=5)
    reference = ttest_ind(treatment - 5, control, equal_var=False, alternative="less")
    assert row["p_value"] == pytest.approx(reference.pvalue)
    interval = ttest_ind(treatment, control, equal_var=False).confidence_interval(0.90)
    assert row["ci"]["low"] == pytest.approx(interval.low)
    assert row["ci"]["high"] == pytest.approx(interval.high)
    assert row["non_inferior"] is True
