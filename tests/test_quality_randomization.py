import pandas as pd

from experimentiq.data_quality.checks import run_quality_checks
from experimentiq.randomization.assignment import hash_assignment
from experimentiq.randomization.srm import sample_ratio_mismatch
from experimentiq.simulation.generator import generate_experiment


def test_hash_assignment_is_deterministic():
    a = hash_assignment("user-1", "exp-9", ["control", "treatment"])
    b = hash_assignment("user-1", "exp-9", ["control", "treatment"])
    assert a == b


def test_srm_detects_mismatch():
    result = sample_ratio_mismatch(
        {"control": 800, "treatment": 200}, {"control": 0.5, "treatment": 0.5}
    )
    assert result["srm_detected"] is True


def test_srm_passes_balanced_design():
    result = sample_ratio_mismatch(
        {"control": 501, "treatment": 499}, {"control": 0.5, "treatment": 0.5}
    )
    assert result["srm_detected"] is False


def test_quality_flags_srm_and_blocks():
    frame = generate_experiment(n_users=1000, scenario="srm", seed=3)
    result = run_quality_checks(frame, expected_allocation={"control": 0.5, "treatment": 0.5})
    assert result["blocks_decision"] is True
    assert "sample_ratio_mismatch" in result["blocking_checks"]


def test_quality_empty_dataset():
    frame = pd.DataFrame(columns=["user_id", "variant"])
    result = run_quality_checks(frame)
    assert result["blocks_decision"] is True


def test_conflicting_assignments_block():
    frame = generate_experiment(n_users=20, seed=1)
    extra = frame.iloc[[0]].copy()
    extra["variant"] = "treatment" if extra["variant"].iloc[0] == "control" else "control"
    dirty = pd.concat([frame, extra], ignore_index=True)
    result = run_quality_checks(dirty)
    assert "duplicate_user_assignments" in result["blocking_checks"]


def test_repeated_rows_are_flagged_not_blocking():
    frame = generate_experiment(n_users=50, scenario="repeated", seed=4)
    result = run_quality_checks(frame)
    checks = [f["check"] for f in result["findings"]]
    assert "repeated_observations" in checks
