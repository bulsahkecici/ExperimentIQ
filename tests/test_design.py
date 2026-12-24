import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from experimentiq.design.duration import estimate_duration
from experimentiq.design.power import power_binary
from experimentiq.design.preregistration import create_preregistration
from experimentiq.design.sample_size import sample_size_binary, sample_size_continuous
from experimentiq.exceptions import ValidationError


def test_sample_size_binary_increases_when_mde_shrinks():
    large = sample_size_binary(0.10, mde_absolute=0.04)
    small = sample_size_binary(0.10, mde_absolute=0.02)
    assert small["n_total"] > large["n_total"]


def test_sample_size_relative_matches_absolute():
    absolute = sample_size_binary(0.10, mde_absolute=0.02)
    relative = sample_size_binary(0.10, mde_relative=0.20)
    assert absolute["n_total"] == relative["n_total"]


def test_unequal_allocation_changes_arm_sizes():
    equal = sample_size_binary(0.12, mde_absolute=0.02, allocation=0.5)
    unequal = sample_size_binary(0.12, mde_absolute=0.02, allocation=0.7)
    assert unequal["n_treatment"] != unequal["n_control"]
    assert (
        equal["n_control"] == equal["n_treatment"]
        or abs(equal["n_control"] - equal["n_treatment"]) <= 1
    )


def test_invalid_baseline_rejected():
    with pytest.raises(ValidationError):
        sample_size_binary(0.0, mde_absolute=0.01)


def test_continuous_sample_size_positive():
    result = sample_size_continuous(10.0, std=4.0, mde_absolute=0.5)
    assert result["n_total"] > 0


def test_power_near_target_at_planned_n():
    design = sample_size_binary(0.10, mde_absolute=0.02, power=0.8)
    power = power_binary(0.10, 0.12, design["n_control"], design["n_treatment"])
    assert 0.75 <= power["power"] <= 0.90


def test_duration_respects_weekly_cycle():
    result = estimate_duration(10000, daily_traffic=1000, min_days=7, weekly_cycle=True)
    assert result["planned_days"] % 7 == 0


def test_preregistration_hash_stable():
    kwargs = dict(
        hypothesis="T > C",
        primary_metric="converted",
        mde=0.02,
        significance_level=0.05,
        statistical_power=0.8,
        planned_sample_size=1000,
        randomization_unit="user_id",
        planned_duration_days=14,
        stopping_rule="fixed_horizon",
        inclusion_criteria="all",
        exclusion_criteria="none",
        guardrail_thresholds={"refund_rate": 0.01},
        decision_criteria={"ship": "primary+guardrails"},
    )
    first = create_preregistration(**kwargs)
    second = create_preregistration(**kwargs)
    assert first.config_hash == second.config_hash


@given(st.floats(min_value=0.05, max_value=0.4), st.floats(min_value=0.01, max_value=0.05))
@settings(max_examples=20, deadline=None)
def test_sample_size_always_positive(baseline, mde):
    if baseline + mde >= 1:
        return
    result = sample_size_binary(baseline, mde_absolute=mde)
    assert result["n_total"] >= 4
