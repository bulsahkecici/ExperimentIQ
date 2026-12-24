"""Behavioural tests for data-quality checks, assignment, and input validation.

Each test builds a dataset with one specific defect and checks that the
corresponding finding is raised (and blocks the decision when it should).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from experimentiq.bayesian.continuous import try_pymc_normal_model
from experimentiq.causal.learners import try_econml_causal_forest
from experimentiq.data_quality.checks import run_quality_checks
from experimentiq.exceptions import InsufficientDataError, ValidationError
from experimentiq.frequentist.ratio import delta_method_ratio
from experimentiq.randomization.assignment import (
    assign_units,
    assignment_balance,
    hash_assignment,
    stratified_block_assignment,
)
from experimentiq.sequential.obrien_fleming import (
    boundary_crossing_probability,
    lan_demets_obf_bounds,
    obf_spend,
    pocock_bounds,
)


def _clean(n: int = 400, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    start = pd.Timestamp("2026-01-01", tz="UTC")
    assigned = start + pd.to_timedelta(rng.integers(0, 7, n), unit="D")
    return pd.DataFrame(
        {
            "user_id": [f"u{i}" for i in range(n)],
            "variant": np.where(np.arange(n) % 2 == 0, "control", "treatment"),
            "converted": rng.binomial(1, 0.1, n),
            "revenue": rng.gamma(2.0, 5.0, n),
            "assignment_timestamp": assigned,
            "event_timestamp": assigned + pd.to_timedelta(3, unit="D"),
        }
    )


def _checks(frame: pd.DataFrame, **kwargs) -> dict[str, dict]:
    """Findings by check name; when a check fires twice the blocking one wins."""
    report = run_quality_checks(frame, **kwargs)
    found: dict[str, dict] = {}
    for finding in report["findings"]:
        current = found.get(finding["check"])
        if current is None or (finding["blocks_decision"] and not current["blocks_decision"]):
            found[finding["check"]] = finding
    return found


def test_clean_dataset_passes():
    report = run_quality_checks(_clean())
    assert report["passed"] and not report["blocks_decision"]


def test_missing_required_columns_and_empty_dataset_block():
    missing = _checks(_clean().drop(columns=["variant"]))
    assert missing["missing_required_columns"]["blocks_decision"]
    empty = _checks(_clean().iloc[:0])
    assert empty["empty_dataset"]["blocks_decision"]


def test_unit_mismatch_and_repeated_rows_are_reported():
    frame = pd.concat([_clean(), _clean().iloc[:50]], ignore_index=True)
    found = _checks(frame, observation_unit="event_id")
    assert found["unit_mismatch"]["severity"] == "warning"
    assert found["repeated_observations"]["details"]["n_rows"] == 450


def test_planned_allocation_with_one_arm_is_blocked():
    report = run_quality_checks(_clean(), expected_allocation={"control": 1.0})
    assert report["blocks_decision"]
    assert {"unexpected_variants"} <= {
        f["check"] for f in report["findings"] if f["blocks_decision"]
    }


def test_non_binary_conversion_and_bad_revenue_are_flagged():
    frame = _clean()
    frame.loc[0, "converted"] = 2
    frame["revenue"] = frame["revenue"].astype(object)
    frame.loc[1, "revenue"] = "n/a"
    frame.loc[2, "revenue"] = 10_000.0
    found = _checks(frame)
    assert found["invalid_metrics"]["blocks_decision"]
    assert "extreme_values" in found


def test_events_before_assignment_are_leakage():
    frame = _clean()
    frame.loc[:9, "event_timestamp"] = frame.loc[:9, "assignment_timestamp"] - pd.Timedelta(days=1)
    found = _checks(frame)
    assert found["data_leakage"]["blocks_decision"]


def test_unparseable_timestamps_block():
    frame = _clean()
    frame["event_timestamp"] = frame["event_timestamp"].astype(str)
    frame.loc[0, "event_timestamp"] = "not a date"
    assert _checks(frame)["invalid_timestamps"]["blocks_decision"]


def test_short_observation_window_is_reported():
    frame = _clean()
    frame["event_timestamp"] = frame["assignment_timestamp"] + pd.Timedelta(hours=2)
    assert "incomplete_observation_windows" in _checks(frame)


def test_users_in_both_arms_block():
    frame = _clean()
    frame = pd.concat([frame, frame.iloc[:20].assign(variant="treatment")], ignore_index=True)
    assert _checks(frame)["duplicate_user_assignments"]["blocks_decision"]


def test_differential_missingness_and_covariate_imbalance():
    rng = np.random.default_rng(3)
    frame = _clean(2000)
    treat = frame["variant"] == "treatment"
    frame["pre_experiment_revenue"] = rng.normal(10, 1, 2000) + treat * 2.0
    frame["device_type"] = np.where(
        treat, "mobile", np.where(rng.random(2000) < 0.5, "mobile", "desktop")
    )
    frame.loc[treat & (rng.random(2000) < 0.3), "revenue"] = np.nan
    found = _checks(frame)
    assert "differential_missingness" in found
    assert "covariate_imbalance" in found


def test_ratio_one_sided_and_input_validation():
    rng = np.random.default_rng(5)
    den_c, den_t = rng.poisson(5, 800) + 1, rng.poisson(5, 800) + 1
    num_c, num_t = rng.binomial(den_c, 0.30), rng.binomial(den_t, 0.34)
    two = delta_method_ratio(num_c, den_c, num_t, den_t)
    greater = delta_method_ratio(num_c, den_c, num_t, den_t, alternative="greater")
    less = delta_method_ratio(num_c, den_c, num_t, den_t, alternative="less")
    assert greater.p_value == pytest.approx(two.p_value / 2)
    assert less.p_value == pytest.approx(1 - greater.p_value)
    assert greater.ci.level == pytest.approx(0.90)
    with pytest.raises(ValidationError):
        delta_method_ratio(num_c[:5], den_c[:4], num_t, den_t)
    with pytest.raises(InsufficientDataError):
        delta_method_ratio(num_c[:1], den_c[:1], num_t, den_t)


def test_hash_assignment_is_stable_and_follows_weights():
    ids = [f"u{i}" for i in range(20_000)]
    first = assign_units(ids, "exp", ["control", "treatment"], weights=[0.7, 0.3])
    again = assign_units(ids, "exp", ["control", "treatment"], weights=[0.7, 0.3])
    assert first.equals(again)
    share = (first["variant"] == "treatment").mean()
    assert share == pytest.approx(0.3, abs=0.01)
    balance = assignment_balance(first, {"control": 0.7, "treatment": 0.3})
    assert abs(balance["treatment"]) < 0.01
    assert hash_assignment("u1", "exp", ["a", "b", "c"]) in {"a", "b", "c"}
    for bad in [
        dict(variants=[]),
        dict(variants=["a"], weights=[0.5, 0.5]),
        dict(variants=["a", "b"], weights=[-1, 2]),
    ]:
        with pytest.raises(ValidationError):
            hash_assignment("u1", "exp", **bad)


def test_stratified_assignment_validates_inputs():
    with pytest.raises(ValidationError):
        stratified_block_assignment(["u1"], {"u1": "s"}, [], None, seed=1)
    with pytest.raises(ValidationError):
        stratified_block_assignment(["u1"], {"u1": "s"}, ["a", "b"], [1.0], seed=1)
    with pytest.raises(ValidationError):
        stratified_block_assignment(["u1", "u2"], {"u1": "s"}, ["a", "b"], None, seed=1)


def test_sequential_boundary_input_validation():
    assert obf_spend(1.0) == pytest.approx(0.05)
    with pytest.raises(ValidationError):
        obf_spend(0.0)
    for bad in ([], [0.5, 0.5], [0.0, 1.0], [1.2]):
        with pytest.raises(ValidationError):
            lan_demets_obf_bounds(bad)
    with pytest.raises(ValidationError):
        lan_demets_obf_bounds([1.0], alpha=1.5)
    with pytest.raises(ValidationError):
        boundary_crossing_probability([0.5, 1.0], [2.0])
    with pytest.raises(ValidationError):
        boundary_crossing_probability([0.5, 0.5], [2.0, 2.0])
    assert pocock_bounds(3)["z_boundary"] == pytest.approx(2.289)
    assert pocock_bounds(8, alpha=0.01)["z_boundary"] > 2.576
    single = lan_demets_obf_bounds([1.0])
    assert single["z_boundaries"][0] == pytest.approx(1.95996, abs=1e-4)


def test_optional_extras_report_unavailability_instead_of_failing():
    """Without the optional extras the functions say so instead of raising."""
    import importlib.util

    if importlib.util.find_spec("pymc") is None:
        result = try_pymc_normal_model(np.ones(10), np.ones(10))
        assert result == {**result, "available": False, "mcmc_used": False}
    if importlib.util.find_spec("econml") is None:
        frame = pd.DataFrame({"y": np.ones(10), "w": [0, 1] * 5, "x": np.arange(10.0)})
        assert try_econml_causal_forest(frame, "y", "w", ["x"])["available"] is False


def test_sample_size_input_validation():
    from experimentiq.design.sample_size import (
        sample_size_binary,
        sample_size_continuous,
        sample_size_ratio,
    )

    bad_binary = [
        dict(baseline_rate=0.1, mde_absolute=0.02, alpha=0.0),
        dict(baseline_rate=0.1, mde_absolute=0.02, power=1.0),
        dict(baseline_rate=0.1, mde_absolute=0.02, allocation=1.0),
        dict(baseline_rate=1.2, mde_absolute=0.02),
        dict(baseline_rate=0.1),
        dict(baseline_rate=0.95, mde_absolute=0.1),
        dict(baseline_rate=0.1, mde_absolute=0.02, n_variants=1),
    ]
    for kwargs in bad_binary:
        with pytest.raises(ValidationError):
            sample_size_binary(**kwargs)
    for kwargs in [
        dict(baseline_mean=1, std=0, mde_absolute=0.1),
        dict(baseline_mean=1, std=1),
        dict(baseline_mean=1, std=1, mde_absolute=0.0),
        dict(baseline_mean=1, std=1, mde_absolute=0.1, n_variants=1),
        dict(baseline_mean=1, std=1, mde_absolute=0.1, std_treatment=0),
    ]:
        with pytest.raises(ValidationError):
            sample_size_continuous(**kwargs)
    assert (
        sample_size_continuous(1, 1, mde_absolute=0.1, n_variants=3)["multiplicity_correction"]
        == "bonferroni"
    )
    with pytest.raises(ValidationError):
        sample_size_ratio(0.3, 1, 1, 0.0, 0.0, mde_absolute=0.01)
    with pytest.raises(ValidationError):
        sample_size_ratio(1.0, 1.0, 1.0, 1.0, 1.0, mde_absolute=0.01)
