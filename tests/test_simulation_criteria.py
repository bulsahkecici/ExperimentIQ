"""BUG-010: acceptance criteria that a wrong method cannot pass."""

import math

import numpy as np
import pytest

from experimentiq.simulation import monte_carlo
from experimentiq.simulation.criteria import (
    LIMITS,
    check_mean,
    check_power,
    check_rate,
    clopper_pearson,
    overall_status,
)
from experimentiq.simulation.decision_suite import SCENARIOS, run_decision_suite


def test_limits_are_close_to_the_nominal_values():
    assert LIMITS["type_i"] == ("max", 0.06)
    assert LIMITS["coverage"] == ("min", 0.94)
    assert LIMITS["fwer"] == ("max", 0.06)
    assert LIMITS["false_ship"] == ("max", 0.03)
    assert monte_carlo.ACCEPTANCE["aa_type_i_max"] == 0.06
    assert monte_carlo.ACCEPTANCE["coverage_min"] == 0.94


@pytest.mark.parametrize(
    ("name", "count", "n", "status"),
    [
        ("type_i", 500, 10_000, "PASS"),
        ("type_i", 750, 10_000, "FAIL"),  # 7.5% was accepted by the old limit of 8%
        ("type_i", 580, 10_000, "INSUFFICIENT_PRECISION"),
        ("type_i", 5, 100, "INSUFFICIENT_PRECISION"),  # 5% exactly, but far too few runs
        ("coverage", 9500, 10_000, "PASS"),
        ("coverage", 9100, 10_000, "FAIL"),  # accepted by the old limit of 90%
        ("ship_without_evidence", 0, 5000, "PASS"),
        ("ship_without_evidence", 0, 100, "INSUFFICIENT_PRECISION"),
    ],
)
def test_a_rate_is_judged_with_its_uncertainty(name, count, n, status):
    assert check_rate(name, count, n)["status"] == status


def test_power_and_means_are_two_sided():
    assert check_power(8000, 10_000, expected=0.80)["status"] == "PASS"
    assert check_power(7200, 10_000, expected=0.80)["status"] == "FAIL"  # accepted before
    assert check_power(8800, 10_000, expected=0.80)["status"] == "FAIL"
    assert check_mean(0.361, 0.001, expected=0.36, tolerance=0.02)["status"] == "PASS"
    assert check_mean(0.15, 0.001, expected=0.36, tolerance=0.02)["status"] == "FAIL"


def test_clopper_pearson_reference_values():
    # R: binom.test(5, 100)$conf.int and the rule 1 - (alpha/2)^(1/n) for zero events
    low, high = clopper_pearson(5, 100, 0.95)
    assert (low, high) == (pytest.approx(0.01643, abs=1e-5), pytest.approx(0.11283, abs=1e-5))
    assert clopper_pearson(0, 100, 0.95) == (0.0, pytest.approx(1 - 0.025 ** (1 / 100)))
    assert clopper_pearson(100, 100, 0.95)[1] == 1.0


def test_overall_status_reports_the_worst_check():
    passed, failed = {"status": "PASS"}, {"status": "FAIL"}
    unclear = {"status": "INSUFFICIENT_PRECISION"}
    assert overall_status({"a": passed, "b": unclear, "c": failed}) == "FAIL"
    assert overall_status({"a": passed, "b": unclear}) == "INSUFFICIENT_PRECISION"
    assert overall_status({"a": passed}) == "PASS"


def test_a_p_value_of_zero_counts_as_a_rejection(monkeypatch):
    """``p_value or 1`` turned the strongest possible evidence into none."""
    row = {"estimate": 1.0, "p_value": 0.0, "ci": {"low": 0.5, "high": 1.5}}
    fake = {"variance_reduction": 0.36, "raw": row, "adjusted": row}
    monkeypatch.setattr(monte_carlo, "cuped_adjust", lambda *args, **kwargs: fake)
    result = monte_carlo.run_cuped(n_sims=5, seed=1)
    assert result["adjusted_type_i"] == 1.0
    assert not result["accepted_type_i"]


def test_the_suite_covers_the_required_situations():
    required = {
        "aa_binary", "rare_events", "small_samples", "heavy_tailed_revenue",
        "zero_inflated_revenue", "unequal_allocation", "clustered", "multiple_guardrails",
        "missing_ci", "missing_bayesian", "practical_threshold", "sequential_null",
        "outcome_dependent_looks",
    }  # fmt: skip
    assert required <= set(SCENARIOS)


@pytest.mark.parametrize("name", SCENARIOS)
def test_every_scenario_runs_end_to_end(name):
    scenario = SCENARIOS[name]
    outcomes = [scenario.simulate(np.random.default_rng(seed)) for seed in range(3)]
    assert all(o.label for o in outcomes)
    if "missing" in name:
        assert {o.label for o in outcomes} == {"INCONCLUSIVE"}


def test_suite_reports_rates_with_uncertainty_and_is_reproducible(monkeypatch):
    from experimentiq.simulation import decision_suite

    monkeypatch.setitem(decision_suite.REPETITIONS, "quick", 40)
    names = ["aa_binary", "positive_effect"]
    first = run_decision_suite("quick", seed=5, scenarios=names)
    again = run_decision_suite("quick", seed=5, scenarios=names, workers=2)
    assert first["scenarios"] == again["scenarios"]
    row = first["scenarios"]["aa_binary"]
    assert row["n_sims"] == 40 and row["power"] is None
    assert row["status"] == "INSUFFICIENT_PRECISION"
    assert 0 <= row["false_ship"]["mc_low"] <= row["false_ship"]["rate"]
    assert row["false_ship"]["mc_high"] <= 1 and math.isfinite(row["rmse"])
    assert first["scenarios"]["positive_effect"]["false_ship"] is None
    with pytest.raises(ValueError, match="mode must be one of"):
        run_decision_suite("huge")


def test_unclear_scenarios_are_extended_once(monkeypatch):
    from experimentiq.simulation import decision_suite

    monkeypatch.setitem(decision_suite.REPETITIONS, "full", 30)
    result = run_decision_suite("full", seed=5, scenarios=["aa_binary"])
    row = result["scenarios"]["aa_binary"]
    assert row["n_sims"] == 120
    assert set(row["first_stage"].values()) == {"INSUFFICIENT_PRECISION"}
