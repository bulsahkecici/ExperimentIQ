"""Variant labels and metrics as they appear in real exports: 0/1 codes, text, currency."""

import numpy as np
import pandas as pd
import pytest

from experimentiq.data_quality.checks import run_quality_checks
from experimentiq.data_quality.schema import normalize_types
from experimentiq.exceptions import ValidationError
from experimentiq.pipeline import analyze_experiment
from experimentiq.simulation.generator import generate_experiment


@pytest.fixture(scope="module")
def frame() -> pd.DataFrame:
    return generate_experiment(n_users=2000, absolute_effect=0.02, scenario="positive", seed=1)


def _estimate(frame: pd.DataFrame, **plan) -> float:
    result = analyze_experiment(frame, experiment={"primary_metric": "converted", **plan})
    return result["analysis"]["frequentist"]["estimate"]


@pytest.mark.parametrize(
    ("control", "treatment"), [(0, 1), (0.0, 1.0), (False, True)], ids=["int", "float", "bool"]
)
def test_coded_variant_labels_give_the_same_estimate(frame, control, treatment):
    coded = frame.assign(variant=frame["variant"].map({"control": control, "treatment": treatment}))
    labels = ("False", "True") if control is False else ("0", "1")
    got = _estimate(coded, control_label=labels[0], treatment_label=labels[1])
    assert got == _estimate(frame)


def test_integer_labels_work_for_abn_and_clusters(frame):
    arms = np.arange(len(frame)) % 3
    abn = frame.assign(variant=arms)
    result = analyze_experiment(
        abn,
        experiment={
            "primary_metric": "converted",
            "control_label": "0",
            "treatment_labels": ["1", "2"],
            "expected_allocation": {"0": 1, "1": 1, "2": 1},
        },
    )
    assert [row["arm"] for row in result["analysis"]["arms"]] == ["1", "2"]

    store = np.arange(len(frame)) // 20
    clustered = frame.assign(store=store, variant=store % 2)
    plan = {"control_label": "0", "treatment_label": "1", "randomization_unit": "store"}
    assert np.isfinite(_estimate(clustered, **plan))


def test_labels_with_missing_values_keep_their_text():
    labels = normalize_types(pd.DataFrame({"variant": [0, 1, None]}))["variant"]
    assert labels.tolist()[:2] == ["0", "1"]
    assert labels.isna().tolist() == [False, False, True]


def test_numbers_stored_as_text_are_parsed(frame):
    text = frame.assign(
        converted=frame["converted"].astype(str), revenue=frame["revenue"].astype(str)
    )
    assert _estimate(text) == _estimate(frame)
    assert text["converted"].iloc[0] in {"0", "1"}  # the caller's frame is not modified


@pytest.mark.parametrize(
    ("column", "value", "plan", "hint"),
    [
        ("converted", "yes", {}, "1 \\(happened\\)"),
        ("score", "high", {"primary_metric": "score", "metric_type": "continuous"}, "currency"),
        ("revenue", "$12.50", {}, "unmapped"),
        ("pre_experiment_revenue", "n/k", {}, "unmapped"),
        ("ratio_numerator", "x", {"metric_type": "ratio"}, "unmapped"),
    ],
)
def test_text_in_a_numeric_column_is_explained(frame, column, value, plan, hint):
    with pytest.raises(ValidationError, match=f"'{column}' must be numeric.*{hint}"):
        _estimate(frame.assign(**{column: value}), **plan)


def test_quality_checks_report_a_text_metric(frame):
    quality = run_quality_checks(
        frame.assign(score="high", pre_experiment_revenue="n/k"),
        primary_metric="score",
        binary_metrics=(),
    )
    messages = [f["message"] for f in quality["findings"] if f["check"] == "invalid_metrics"]
    assert quality["blocks_decision"]
    assert messages == ["score must be numeric; found text such as 'high'."]
