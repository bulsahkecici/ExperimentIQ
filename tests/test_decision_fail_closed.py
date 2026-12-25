"""BUG-003, BUG-004, BUG-005: missing or malformed evidence must never ship."""

import math

import numpy as np
import pandas as pd
import pytest

from experimentiq.decision.engine import DecisionPolicy, decide
from experimentiq.exceptions import ValidationError
from experimentiq.pipeline import analyze_experiment

GOOD = {"p_value": 0.001, "estimate": 0.10, "ci": {"low": 0.05, "high": 0.15}}
PASSED = {"metric": "latency", "margin": 1.0, "higher_is_better": False, "non_inferior": True}


def _decide(frequentist=GOOD, bayesian=None, guardrails=(), policy=None, **kwargs):
    decision = decide(
        quality={"passed": True, "blocks_decision": False},
        frequentist=frequentist,
        bayesian=bayesian,
        guardrails=list(guardrails),
        planned_sample_size=200,
        observed_sample_size=200,
        policy=DecisionPolicy(minimum_practical_effect=0.02, **(policy or {})),
        preregistered=True,
        **kwargs,
    )
    return decision.label.value, decision.reason_codes


def test_complete_evidence_ships():
    assert _decide()[0] == "SHIP"
    assert _decide(
        bayesian={"expected_loss_ship": 0.001},
        guardrails=[PASSED],
        policy={"max_expected_loss": 0.01},
    )[0] == "SHIP"  # fmt: skip


# BUG-003


@pytest.mark.parametrize(
    ("ci", "code"),
    [
        (None, "MISSING_CONFIDENCE_INTERVAL"),
        ({}, "MISSING_CONFIDENCE_INTERVAL"),
        ({"high": 0.15}, "MISSING_CONFIDENCE_INTERVAL"),
        ({"low": 0.05}, "MISSING_CONFIDENCE_INTERVAL"),
        ({"low": 0.05, "high": None}, "MISSING_CONFIDENCE_INTERVAL"),
        ({"low": math.nan, "high": 0.15}, "INVALID_CONFIDENCE_INTERVAL"),
        ({"low": 0.05, "high": math.inf}, "INVALID_CONFIDENCE_INTERVAL"),
        ({"low": 0.15, "high": 0.05}, "INVALID_CONFIDENCE_INTERVAL"),
        ({"low": 0.10, "high": 0.10}, "INVALID_CONFIDENCE_INTERVAL"),
        ({"low": 0.12, "high": 0.15}, "INVALID_CONFIDENCE_INTERVAL"),  # excludes the estimate
        ({"low": "wide", "high": 0.15}, "INVALID_CONFIDENCE_INTERVAL"),
        ([0.05, 0.15], "INVALID_CONFIDENCE_INTERVAL"),
        ({"low": 0.01, "high": 0.19}, "PRACTICAL_EFFECT_NOT_CONFIRMED"),
        ({"low": 0.02, "high": 0.18}, "PRACTICAL_EFFECT_NOT_CONFIRMED"),
    ],
)
def test_interval_is_required_and_checked(ci, code):
    label, reasons = _decide({**GOOD, "ci": ci})
    assert label != "SHIP"
    assert code in reasons


def test_lower_is_better_uses_the_upper_bound():
    reduction = {"p_value": 0.001, "estimate": -0.10, "ci": {"low": -0.19, "high": -0.05}}
    assert _decide(reduction, higher_is_better=False)[0] == "SHIP"
    weak = {**reduction, "ci": {"low": -0.19, "high": -0.01}}
    label, reasons = _decide(weak, higher_is_better=False)
    assert label != "SHIP" and "PRACTICAL_EFFECT_NOT_CONFIRMED" in reasons
    label, reasons = _decide({**reduction, "ci": {"low": -0.19}}, higher_is_better=False)
    assert label != "SHIP" and "MISSING_CONFIDENCE_INTERVAL" in reasons


@pytest.mark.parametrize("p_value", [None, math.nan, -0.1, 1.5])
def test_p_value_is_required_and_checked(p_value):
    label, reasons = _decide({**GOOD, "p_value": p_value})
    assert label != "SHIP"
    assert "INVALID_P_VALUE" in reasons


@pytest.mark.parametrize("estimate", [None, math.nan, math.inf])
def test_estimate_is_required_and_checked(estimate):
    label, reasons = _decide({**GOOD, "estimate": estimate})
    assert label != "SHIP"
    assert "INVALID_ESTIMATE" in reasons


# BUG-004


@pytest.mark.parametrize(
    ("bayesian", "code"),
    [
        (None, "MISSING_BAYESIAN_EVIDENCE"),
        ({"error": "sampler failed"}, "MISSING_BAYESIAN_EVIDENCE"),
        ({"probability_of_superiority": 0.99}, "MISSING_EXPECTED_LOSS"),
        ({"expected_loss_ship": None}, "MISSING_EXPECTED_LOSS"),
        ({"expected_loss_ship": math.nan}, "INVALID_EXPECTED_LOSS"),
        ({"expected_loss_ship": math.inf}, "INVALID_EXPECTED_LOSS"),
        ({"expected_loss_ship": -0.5}, "INVALID_EXPECTED_LOSS"),
        ({"expected_loss_ship": "low"}, "INVALID_EXPECTED_LOSS"),
        ({"expected_loss_ship": 0.02}, "EXPECTED_LOSS_ABOVE_THRESHOLD"),
    ],
)
def test_expected_loss_is_required_when_the_plan_sets_a_limit(bayesian, code):
    label, reasons = _decide(bayesian=bayesian, policy={"max_expected_loss": 0.01})
    assert label != "SHIP"
    assert code in reasons
    if bayesian is None or "error" not in bayesian:
        assert _decide(bayesian=bayesian)[0] == "SHIP"  # no limit, no requirement


@pytest.mark.parametrize("limit", [math.nan, math.inf, -0.01])
def test_expected_loss_limit_itself_is_checked(limit):
    with pytest.raises(ValidationError, match="max_expected_loss"):
        _decide(policy={"max_expected_loss": limit})


def test_metric_without_bayesian_analysis_says_so():
    rng = np.random.default_rng(1)
    n = 4000
    variant = np.where(np.arange(n) % 2, "treatment", "control")
    visits = rng.poisson(3, n) + 1
    frame = pd.DataFrame(
        {
            "user_id": np.arange(n),
            "variant": variant,
            "ratio_numerator": rng.binomial(visits, np.where(variant == "control", 0.2, 0.3)),
            "ratio_denominator": visits,
        }
    )
    plan = {
        "primary_metric": "ctr",
        "metric_type": "ratio",
        "preregistered": True,
        "planned_sample_size": n,
        "minimum_practical_effect": 0.01,
    }
    assert analyze_experiment(frame, experiment=plan)["decision"]["label"] == "SHIP"
    limited = analyze_experiment(frame, experiment={**plan, "max_expected_loss": 0.01})
    assert limited["decision"]["label"] != "SHIP"
    assert "UNSUPPORTED_BAYESIAN_METRIC" in limited["decision"]["reason_codes"]


def test_failed_bayesian_model_fails_closed(monkeypatch):
    from experimentiq import pipeline
    from experimentiq.simulation.generator import generate_experiment

    def broken(**kwargs):
        raise FloatingPointError("overflow")

    monkeypatch.setattr(pipeline, "beta_binomial_ab", broken)
    frame = generate_experiment(n_users=4000, absolute_effect=0.1, scenario="positive")
    plan = {"preregistered": True, "planned_sample_size": 4000, "minimum_practical_effect": 0.02}
    result = analyze_experiment(frame, experiment={**plan, "max_expected_loss": 0.01})
    assert result["decision"]["label"] != "SHIP"
    assert "MISSING_BAYESIAN_EVIDENCE" in result["decision"]["reason_codes"]
    assert "overflow" in result["analysis"]["bayesian"]["error"]


# BUG-005


@pytest.mark.parametrize(
    ("guardrail", "code"),
    [
        ({"metric": "latency"}, "GUARDRAIL_RESULT_MISSING"),
        ({"metric": "latency", "non_inferior": None}, "GUARDRAIL_RESULT_MISSING"),
        ({"metric": "latency", "non_inferior": "yes"}, "GUARDRAIL_RESULT_INVALID"),
        ({"metric": "latency", "non_inferior": 1}, "GUARDRAIL_RESULT_INVALID"),
        ("latency", "GUARDRAIL_RESULT_INVALID"),
        ({**PASSED, "error": "column not found"}, "GUARDRAIL_NOT_EVALUATED"),
        ({**PASSED, "p_value": math.nan}, "GUARDRAIL_RESULT_INVALID"),
        ({**PASSED, "ci": {"low": math.nan, "high": 1}}, "GUARDRAIL_RESULT_INVALID"),
        ({**PASSED, "non_inferior": False}, "GUARDRAIL_NON_INFERIORITY_FAILED"),
    ],
)
def test_guardrail_must_have_passed(guardrail, code):
    label, reasons = _decide(guardrails=[PASSED, guardrail])
    assert label != "SHIP"
    assert code in reasons


def test_planned_guardrails_must_all_be_present():
    planned = [
        {"metric": "latency", "margin": 1.0, "higher_is_better": False},
        {"metric": "refunds", "margin": 0.01, "higher_is_better": False},
    ]
    label, reasons = _decide(guardrails=[], planned_guardrails=planned)
    assert label != "SHIP" and "GUARDRAIL_NOT_EVALUATED" in reasons
    label, reasons = _decide(guardrails=[PASSED], planned_guardrails=planned)
    assert label != "SHIP" and "GUARDRAIL_NOT_EVALUATED" in reasons
    refunds = {**planned[1], "non_inferior": True}
    assert _decide(guardrails=[PASSED, refunds], planned_guardrails=planned)[0] == "SHIP"

    # A result computed with a looser margin or the other direction is another test.
    for change in ({"margin": 5.0}, {"higher_is_better": True}):
        label, reasons = _decide(
            guardrails=[PASSED, {**refunds, **change}], planned_guardrails=planned
        )
        assert label != "SHIP" and "GUARDRAIL_NOT_EVALUATED" in reasons


def test_no_guardrails_is_not_the_same_as_unevaluated_guardrails():
    label, reasons = _decide(planned_guardrails=[])
    assert label == "SHIP" and "GUARDRAILS_NOT_CONFIGURED" in reasons


def test_guardrails_can_only_be_waived_by_the_policy():
    waived = _decide(guardrails=[{"metric": "x"}], policy={"require_guardrails": False})
    assert waived[0] == "SHIP"
