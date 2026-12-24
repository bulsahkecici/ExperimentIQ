"""Lower-is-better metrics and A/B/n (multi-arm) analysis."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from experimentiq.bayesian.binary import beta_binomial_ab
from experimentiq.bayesian.continuous import bayesian_bootstrap_means
from experimentiq.decision.engine import Decision, DecisionPolicy, decide
from experimentiq.exceptions import ValidationError
from experimentiq.pipeline import (
    analyze_experiment,
    check_direction,
    combine_arm_decisions,
    compare_arms,
    treatment_arms,
)
from experimentiq.sequential.monitor import sequential_monitor
from experimentiq.simulation.generator import generate_experiment
from experimentiq.types import DecisionLabel

N = 6000


def _swap_arms(frame: pd.DataFrame) -> pd.DataFrame:
    """Relabel so that the arm with the higher rate becomes control."""
    out = frame.copy()
    out["variant"] = out["variant"].map({"control": "treatment", "treatment": "control"})
    return out


def _config(**overrides):
    return {
        "name": "direction",
        "primary_metric": "converted",
        "metric_type": "binary",
        "alpha": 0.05,
        "minimum_practical_effect": 0.01,
        "planned_sample_size": N,
        "preregistered": True,
        **overrides,
    }


# --- Direction: building blocks ---------------------------------------------------


def test_check_direction_requires_the_one_sided_test_to_point_at_improvement():
    check_direction("two-sided", True)
    check_direction("greater", True)
    check_direction("two-sided", False)
    check_direction("less", False)
    with pytest.raises(ValidationError, match="higher is better"):
        check_direction("less", True)
    with pytest.raises(ValidationError, match="lower is better"):
        check_direction("greater", False)


def test_beta_binomial_orientation_mirrors_the_probabilities():
    higher = beta_binomial_ab(100, 1000, 80, 1000, seed=1)
    lower = beta_binomial_ab(100, 1000, 80, 1000, seed=1, higher_is_better=False)
    assert lower["posterior_mean_lift"] == pytest.approx(higher["posterior_mean_lift"])
    assert lower["probability_of_superiority"] == pytest.approx(
        1 - higher["probability_of_superiority"]
    )
    assert lower["expected_loss_ship"] == pytest.approx(higher["expected_loss_keep_control"])
    assert lower["probability_of_superiority"] > 0.9  # 8% is better than 10% for churn


def test_bayesian_bootstrap_orientation():
    rng = np.random.default_rng(3)
    control, treatment = rng.normal(100, 10, 500), rng.normal(97, 10, 500)
    higher = bayesian_bootstrap_means(control, treatment, n_draws=2000)
    lower = bayesian_bootstrap_means(control, treatment, n_draws=2000, higher_is_better=False)
    assert lower["probability_of_superiority"] == pytest.approx(
        1 - higher["probability_of_superiority"]
    )
    assert lower["probability_of_superiority"] > 0.99


def test_sequential_boundaries_follow_the_direction():
    looks = [
        {
            "n_control": 2000,
            "n_treatment": 2000,
            "conversions_control": 300,
            "conversions_treatment": 200,
        }
    ]
    assert sequential_monitor(looks, 4000)["decision"] == "STOP_HARM"
    lower = sequential_monitor(looks, 4000, higher_is_better=False)
    assert lower["decision"] == "STOP_EFFICACY"
    assert lower["interim_looks"][0]["z"] < 0  # reported z stays treatment minus control


def test_decision_rule_uses_the_improvement_for_lower_is_better():
    frequentist = {"estimate": -0.03, "p_value": 1e-6, "ci": {"low": -0.04, "high": -0.02}}
    common = {
        "quality": {"passed": True, "blocks_decision": False},
        "frequentist": frequentist,
        "bayesian": None,
        "guardrails": [],
        "planned_sample_size": 1000,
        "observed_sample_size": 1000,
        "policy": DecisionPolicy(minimum_practical_effect=0.01),
        "preregistered": True,
    }
    shipped = decide(**common, higher_is_better=False)
    assert shipped.label == DecisionLabel.SHIP
    assert shipped.evidence["improvement"] == pytest.approx(0.03)
    assert shipped.evidence["improvement_ci_low"] == pytest.approx(0.02)
    assert decide(**common).label == DecisionLabel.DO_NOT_SHIP
    # The bound that must clear the threshold is the CI *upper* bound, negated.
    marginal = {**frequentist, "ci": {"low": -0.05, "high": -0.005}}
    assert (
        decide(**{**common, "frequentist": marginal}, higher_is_better=False).label
        != DecisionLabel.SHIP
    )


# --- Direction: pipeline ------------------------------------------------------------


def test_pipeline_ships_a_reduction_only_for_a_lower_is_better_metric():
    frame = _swap_arms(
        generate_experiment(n_users=N, seed=21, scenario="positive", absolute_effect=0.03)
    )
    lower = analyze_experiment(
        frame, experiment=_config(higher_is_better=False, monthly_users=10_000)
    )
    assert lower["analysis"]["frequentist"]["estimate"] < 0
    assert lower["decision"]["label"] == "SHIP"
    assert lower["impact"]["base"]["incremental_units"] > 0  # units avoided
    assert lower["impact"]["higher_is_better"] is False
    assert "lower-is-better" in lower["impact"]["uncertainty_note"]

    higher = analyze_experiment(frame, experiment=_config())
    assert higher["decision"]["label"] == "DO_NOT_SHIP"


def test_pipeline_one_sided_lower_is_better():
    frame = _swap_arms(
        generate_experiment(n_users=N, seed=22, scenario="positive", absolute_effect=0.03)
    )
    result = analyze_experiment(
        frame, experiment=_config(higher_is_better=False, alternative="less")
    )
    assert result["analysis"]["frequentist"]["alternative"] == "less"
    assert result["decision"]["label"] == "SHIP"
    with pytest.raises(ValidationError):
        analyze_experiment(frame, experiment=_config(higher_is_better=False, alternative="greater"))


def test_higher_is_better_accepts_string_flags():
    frame = _swap_arms(
        generate_experiment(n_users=N, seed=23, scenario="positive", absolute_effect=0.03)
    )
    result = analyze_experiment(frame, experiment=_config(higher_is_better="false"))
    assert result["analysis"]["methodology"]["higher_is_better"] is False


# --- Multi-arm: building blocks -----------------------------------------------------


def test_treatment_arms_come_from_labels_or_allocation():
    assert treatment_arms({}, "control", None) == ["treatment"]
    assert treatment_arms({"treatment_labels": ["b", "c"]}, "control", None) == ["b", "c"]
    allocation = {"control": 0.4, "a": 0.3, "b": 0.3}
    assert treatment_arms({}, "control", allocation) == ["a", "b"]
    with pytest.raises(ValidationError, match="control label"):
        treatment_arms({"treatment_labels": ["control"]}, "control", None)
    with pytest.raises(ValidationError, match="unique"):
        treatment_arms({"treatment_labels": ["a", "a"]}, "control", None)


def _null_units(
    rng: np.random.Generator, n_per_arm: int, arms: list[str], rate: float = 0.1
) -> pd.DataFrame:
    labels = ["control", *arms]
    return pd.DataFrame(
        {
            "user_id": np.arange(n_per_arm * len(labels)),
            "variant": np.repeat(labels, n_per_arm),
            "converted": rng.binomial(1, rate, n_per_arm * len(labels)),
        }
    )


def test_multi_arm_family_controls_the_family_wise_error_rate():
    """Global null with three arms: Holm keeps FWER at alpha; unadjusted tests do not."""
    rng = np.random.default_rng(2026)
    arms = ["a", "b", "c"]
    n_sim = 400
    any_holm = any_raw = joint_cover = 0
    for _ in range(n_sim):
        units = _null_units(rng, 500, arms)
        out = compare_arms(
            units,
            metric="converted",
            metric_type="binary",
            unit_col="user_id",
            control_label="control",
            treatment_labels=arms,
            alpha=0.05,
        )
        family = out["family"]
        any_holm += any(r["reject"] for r in family["results"])
        any_raw += any(r["p_value"] < 0.05 for r in family["results"])
        joint_cover += all(t[0].ci.low <= 0 <= t[0].ci.high for t in out["tests"].values())
    se = np.sqrt(0.05 * 0.95 / n_sim)
    assert any_holm / n_sim <= 0.05 + 3 * se
    assert any_raw / n_sim > any_holm / n_sim
    assert joint_cover / n_sim >= 0.95 - 3 * se
    assert family["interval_level"] == pytest.approx(1 - 0.05 / 3)


def test_single_arm_comparison_has_no_family_correction():
    units = _null_units(np.random.default_rng(1), 200, ["treatment"])
    out = compare_arms(
        units,
        metric="converted",
        metric_type="binary",
        unit_col="user_id",
        control_label="control",
        treatment_labels=["treatment"],
        alpha=0.05,
    )
    assert out["family"] is None
    assert out["tests"]["treatment"][0].ci.level == pytest.approx(0.95)


def _decision(label: DecisionLabel, *codes: str) -> Decision:
    return Decision(label, list(codes), f"{label.value} explanation")


def test_combine_recommends_the_best_shippable_arm():
    decisions = {
        "a": _decision(DecisionLabel.SHIP),
        "b": _decision(DecisionLabel.SHIP),
        "c": _decision(DecisionLabel.STOP_FOR_HARM),
    }
    payload, arm = combine_arm_decisions(decisions, {"a": 0.02, "b": 0.03, "c": -0.05})
    assert arm == "b"
    assert payload["label"] == "SHIP"
    assert payload["arm"] == "b"
    assert "'a'" in payload["explanation"]
    assert payload["per_arm"]["c"]["label"] == "STOP_FOR_HARM"


@pytest.mark.parametrize(
    ("labels", "expected"),
    [
        ({"a": DecisionLabel.STOP_FOR_HARM, "b": DecisionLabel.INCONCLUSIVE}, "STOP_FOR_HARM"),
        (
            {"a": DecisionLabel.CONTINUE_EXPERIMENT, "b": DecisionLabel.CONTINUE_EXPERIMENT},
            "CONTINUE_EXPERIMENT",
        ),
        ({"a": DecisionLabel.DO_NOT_SHIP, "b": DecisionLabel.INCONCLUSIVE}, "INCONCLUSIVE"),
        ({"a": DecisionLabel.DO_NOT_SHIP, "b": DecisionLabel.DO_NOT_SHIP}, "DO_NOT_SHIP"),
        (
            {"a": DecisionLabel.INVALID_EXPERIMENT, "b": DecisionLabel.INVALID_EXPERIMENT},
            "INVALID_EXPERIMENT",
        ),
    ],
)
def test_combine_without_a_shippable_arm(labels, expected):
    payload, _ = combine_arm_decisions(
        {a: _decision(lbl) for a, lbl in labels.items()}, {"a": 0.0, "b": 0.01}
    )
    assert payload["label"] == expected
    assert payload["explanation"].startswith("No arm meets the SHIP rule")


# --- Multi-arm: pipeline ------------------------------------------------------------


def _three_arm_frame(n_users: int, seed: int, effect_b: float) -> pd.DataFrame:
    frame = generate_experiment(n_users=n_users, seed=seed, scenario="aa", n_variants=3)
    frame["variant"] = frame["variant"].map(
        {"control": "control", "treatment": "a", "treatment2": "b"}
    )
    rng = np.random.default_rng(seed + 1)
    is_b = frame["variant"] == "b"
    frame.loc[is_b, "converted"] = rng.binomial(1, 0.10 + effect_b, int(is_b.sum()))
    frame.loc[is_b & (frame["converted"] == 0), "revenue"] = 0.0
    return frame


def test_pipeline_ships_the_winning_arm_of_an_abn_test():
    n = 9000
    frame = _three_arm_frame(n, seed=31, effect_b=0.04)
    allocation = {"control": 1 / 3, "a": 1 / 3, "b": 1 / 3}
    result = analyze_experiment(
        frame, experiment=_config(planned_sample_size=n, expected_allocation=allocation)
    )
    analysis = result["analysis"]
    assert result["decision"]["label"] == "SHIP"
    assert result["decision"]["arm"] == "b"
    assert result["decision"]["per_arm"]["a"]["label"] != "SHIP"
    assert [row["arm"] for row in analysis["arms"]] == ["a", "b"]
    assert analysis["methodology"]["treatment_arms"] == ["a", "b"]
    assert analysis["methodology"]["detailed_arm"] == "b"
    assert analysis["multiple_testing"]["method"] == "holm"
    for row in analysis["arms"]:
        assert row["p_value_holm"] >= row["p_value"]
        assert row["ci"]["level"] == pytest.approx(0.975)
    # The detailed view (frequentist, descriptives) refers to the recommended arm.
    assert analysis["frequentist"]["estimate"] == pytest.approx(analysis["arms"][1]["estimate"])
    assert result["n_units"] == n
    assert "multiplicity" in analysis["methodology"]


def test_pipeline_abn_without_a_winner_is_not_shipped():
    n = 9000
    frame = _three_arm_frame(n, seed=32, effect_b=0.0)
    result = analyze_experiment(
        frame,
        experiment=_config(planned_sample_size=n, treatment_labels=["a", "b"]),
    )
    assert result["decision"]["label"] in {"INCONCLUSIVE", "DO_NOT_SHIP"}
    assert result["decision"]["explanation"].startswith("No arm meets the SHIP rule")
    assert len(result["analysis"]["arms"]) == 2


def test_pipeline_abn_missing_arm_is_blocked_or_reported():
    frame = _three_arm_frame(3000, seed=33, effect_b=0.0)
    frame = frame.loc[frame["variant"] != "b"]
    allocation = {"control": 1 / 3, "a": 1 / 3, "b": 1 / 3}
    result = analyze_experiment(frame, experiment=_config(expected_allocation=allocation))
    assert result["decision"]["label"] == "INVALID_EXPERIMENT"


# --- Reports ------------------------------------------------------------------------


def test_abn_reports_list_every_arm_and_the_direction():
    from experimentiq.reporting.export import export_report

    n = 9000
    frame = _three_arm_frame(n, seed=31, effect_b=0.04)
    result = analyze_experiment(
        frame, experiment=_config(planned_sample_size=n, treatment_labels=["a", "b"])
    )
    report = result["report"]
    assert report["direction"] == "higher_is_better"
    assert [row["arm"] for row in report["arms"]] == ["a", "b"]
    markdown = export_report(report, "markdown")
    assert "## Treatment arms" in markdown
    assert "| b |" in markdown
    csv_text = export_report(report, "csv")
    assert "arm:b:p_value_holm" in csv_text
    assert "Treatment arms (A/B/n)" in export_report(report, "html")
    assert isinstance(export_report(report, "pdf"), bytes)


def test_html_report_escapes_user_supplied_text():
    """Regression: the HTML template rendered experiment names without escaping."""
    from experimentiq.reporting.export import export_report

    frame = generate_experiment(n_users=2000, seed=5)
    result = analyze_experiment(
        frame, experiment=_config(name="<script>alert(1)</script>", planned_sample_size=2000)
    )
    html = export_report(result["report"], "html")
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html
