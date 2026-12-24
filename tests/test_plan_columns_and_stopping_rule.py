"""Plans that go beyond the defaults: clusters, custom columns, interim looks."""

import numpy as np
import pandas as pd
import pytest

from experimentiq.data_quality.checks import aggregate_to_unit, run_quality_checks
from experimentiq.exceptions import ValidationError
from experimentiq.pipeline import analyze_experiment, check_stopping_rule
from experimentiq.reporting.export import export_report
from experimentiq.sequential.obrien_fleming import lan_demets_obf_bounds
from experimentiq.simulation.generator import generate_experiment

HALF = {"control": 0.5, "treatment": 0.5}
PLANNED = 13380


def _plan(**overrides):
    return {
        "primary_metric": "converted",
        "metric_type": "binary",
        "planned_sample_size": PLANNED,
        "minimum_practical_effect": 0.005,
        "expected_allocation": HALF,
        "preregistered": True,
        **overrides,
    }


def _frame(n: int = PLANNED, effect: float = 0.025, scenario: str = "positive", seed: int = 42):
    return generate_experiment(n_users=n, absolute_effect=effect, scenario=scenario, seed=seed)


# --- Cluster randomization -----------------------------------------------------


def _clustered(seed: int, n_clusters: int = 60) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    cluster = np.repeat(np.arange(n_clusters), rng.integers(20, 400, n_clusters))
    arm = np.where(rng.random(n_clusters) < 0.5, "treatment", "control")
    return pd.DataFrame(
        {
            "user_id": np.arange(cluster.size),
            "store": cluster,
            "variant": arm[cluster],
            "converted": rng.binomial(1, 0.1, cluster.size),
        }
    )


def test_srm_counts_clusters_not_users():
    blocked = [
        run_quality_checks(_clustered(s), expected_allocation=HALF, randomization_unit="store")[
            "blocks_decision"
        ]
        for s in range(40)
    ]
    assert sum(blocked) == 0
    # The same data tested per user would be rejected almost every time.
    per_user = [
        run_quality_checks(_clustered(s), expected_allocation=HALF)["blocks_decision"]
        for s in range(40)
    ]
    assert sum(per_user) > 20


def test_srm_still_detects_a_cluster_imbalance():
    frame = _clustered(1, n_clusters=200)
    frame["variant"] = np.where(frame["store"] < 150, "treatment", "control")
    report = run_quality_checks(frame, expected_allocation=HALF, randomization_unit="store")
    assert report["blocking_checks"] == ["sample_ratio_mismatch"]


def test_cluster_with_both_variants_is_blocked():
    frame = _clustered(2)
    first = frame.index[frame["store"] == 0][0]
    frame.loc[first, "variant"] = (
        "control" if frame.loc[first, "variant"] == "treatment" else "treatment"
    )
    report = run_quality_checks(frame, expected_allocation=HALF, randomization_unit="store")
    assert "split_clusters" in report["blocking_checks"]


# --- Guardrails and covariates outside the standard schema ----------------------


def _guardrail(frame, **spec):
    spec = {"metric": "latency_ms", "margin": 5, "higher_is_better": False, **spec}
    result = analyze_experiment(frame, experiment=_plan(guardrails=[spec]))
    return result["analysis"]["guardrails"][0], result["decision"]["label"]


def test_custom_guardrail_column_is_tested():
    frame = _frame()
    frame["latency_ms"] = np.random.default_rng(1).normal(200, 20, len(frame))
    row, label = _guardrail(frame)
    assert row["non_inferior"] and label == "SHIP"
    frame.loc[frame["variant"] == "treatment", "latency_ms"] += 30
    row, label = _guardrail(frame)
    assert row["harm"] and label == "STOP_FOR_HARM"


def test_custom_guardrail_aggregation():
    users = _frame(600)
    events = pd.concat([users, users], ignore_index=True)
    events["latency_ms"] = np.repeat([100.0, 300.0], len(users))
    # Per user: mean 200, sum 400. The shift below is 10 per event.
    events.loc[events["variant"] == "treatment", "latency_ms"] += 10
    assert _guardrail(events)[0]["estimate"] == pytest.approx(10)
    assert _guardrail(events, aggregation="sum")[0]["estimate"] == pytest.approx(20)
    events["latency_ms"] = "slow"
    with pytest.raises(ValidationError, match="must be numeric"):
        _guardrail(events)


def test_missing_values_do_not_become_zero():
    users = _frame(600)
    users["revenue"] = 10.0
    events = pd.concat([users, users], ignore_index=True)
    events.loc[events["user_id"] == "u000001", "revenue"] = np.nan  # nothing observed
    events.loc[events.index[events["user_id"] == "u000002"][0], "revenue"] = np.nan
    units = aggregate_to_unit(events).set_index("user_id")["revenue"]
    assert np.isnan(units["u000001"])
    assert units["u000002"] == 10 and units["u000003"] == 20

    # Lost revenue logging in one arm is not a drop in revenue.
    lost = (users["variant"] == "treatment") & (users.index % 2 == 0)
    users.loc[lost, "revenue"] = np.nan
    row, _ = _guardrail(users, metric="revenue", margin=1, higher_is_better=True)
    assert row["estimate"] == 0 and not row["harm"]


def test_ratio_metric_drops_units_with_missing_parts():
    frame = _frame(2000)
    frame["ratio_denominator"] = 2.0
    frame["ratio_numerator"] = frame["converted"].astype(float)
    frame.loc[:49, "ratio_numerator"] = np.nan
    freq = analyze_experiment(
        frame, experiment=_plan(metric_type="ratio", primary_metric="rate", guardrails=[])
    )["analysis"]["frequentist"]
    assert freq["n_control"] + freq["n_treatment"] == 1950
    assert 0 <= freq["p_value"] <= 1


def test_custom_cuped_covariate_is_used_or_reported():
    frame = _frame(3000)
    frame["prior_score"] = frame["converted"] + np.random.default_rng(3).normal(0, 0.2, len(frame))
    analysis = analyze_experiment(frame, experiment=_plan(cuped_covariate="prior_score"))[
        "analysis"
    ]
    assert analysis["cuped"]["variance_reduction"] > 0.3

    missing = analyze_experiment(frame, experiment=_plan(cuped_covariate="absent"))["analysis"]
    assert missing["cuped"] is None
    assert any("'absent' is not in the dataset" in w for w in missing["warnings"])

    # A frozen plan stores None when no covariate was chosen: the default applies.
    default = analyze_experiment(frame, experiment=_plan(cuped_covariate=None))["analysis"]
    assert default["cuped"]["n"] == 3000

    frame["prior_score"] = "high"
    with pytest.raises(ValidationError, match="must be numeric"):
        analyze_experiment(frame, experiment=_plan(cuped_covariate="prior_score"))


# --- O'Brien-Fleming stopping rule ------------------------------------------------


def _look(frame, prior=None, **overrides):
    plan = _plan(stopping_rule="obrien_fleming", **overrides)
    return analyze_experiment(frame, experiment=plan, prior_looks=prior)


def test_efficacy_crossing_at_an_interim_look_ships_early():
    frame = _frame(effect=0.05)
    result = _look(frame.iloc[: PLANNED // 2])
    sequential = result["analysis"]["sequential"]
    assert sequential["decision"] == "STOP_EFFICACY"
    assert result["decision"]["label"] == "SHIP"
    assert "SEQUENTIAL_STOP" in result["decision"]["reason_codes"]
    # The same data under a fixed horizon must wait for the planned sample.
    fixed = analyze_experiment(frame.iloc[: PLANNED // 2], experiment=_plan())
    assert fixed["decision"]["label"] == "CONTINUE_EXPERIMENT"
    assert fixed["analysis"]["sequential"] is None


def test_interim_interval_is_the_repeated_confidence_interval():
    result = _look(_frame().iloc[: PLANNED // 2])
    freq = result["analysis"]["frequentist"]
    boundary = result["analysis"]["sequential"]["interim_looks"][0]["z_boundary"]
    assert boundary > 2.9
    assert freq["ci"]["method"] == "repeated_obrien_fleming"
    half_width = (freq["ci"]["high"] - freq["ci"]["low"]) / 2
    assert half_width == pytest.approx(boundary * freq["extras"]["se_unpooled"])


def test_looks_accumulate_and_the_last_one_is_final():
    frame = _frame(scenario="aa", seed=5)
    first = _look(frame.iloc[: PLANNED // 2])["analysis"]["sequential"]["current_look"]
    # Analysing the same data again repeats the look instead of adding one.
    again = _look(frame.iloc[: PLANNED // 2], prior=[first])
    assert len(again["analysis"]["sequential"]["bounds"]["z_boundaries"]) == 1

    final = _look(frame, prior=[first, first])
    sequential = final["analysis"]["sequential"]
    assert len(sequential["bounds"]["z_boundaries"]) == 2
    assert sequential["bounds"]["alpha_spent_cumulative"][-1] == pytest.approx(0.05)
    assert final["decision"]["label"] in {"INCONCLUSIVE", "DO_NOT_SHIP"}
    with pytest.raises(ValidationError, match="upload the cumulative data"):
        _look(frame.iloc[:4000], prior=[first])


def test_harm_crossing_stops_the_experiment():
    result = _look(_frame(effect=0.05, scenario="negative").iloc[: PLANNED // 2])
    assert result["decision"]["label"] == "STOP_FOR_HARM"


def test_invalid_data_takes_no_look():
    frame = _frame()
    skewed = frame.loc[(frame["variant"] == "treatment") | (frame.index % 2 == 0)]
    result = _look(skewed)
    assert result["decision"]["label"] == "INVALID_EXPERIMENT"
    assert result["analysis"]["sequential"] is None


def test_overrun_keeps_the_overall_error_rate():
    """Two looks, the second at 120% of the planned sample."""
    bounds = lan_demets_obf_bounds([0.5 / 1.2, 1.0], spending_time=[0.5, 1.0])["z_boundaries"]
    rng = np.random.default_rng(0)
    s1 = rng.normal(0, np.sqrt(0.5), 400_000)
    s2 = s1 + rng.normal(0, np.sqrt(0.7), s1.size)
    z1, z2 = s1 / np.sqrt(0.5), s2 / np.sqrt(1.2)
    rate = np.mean((abs(z1) >= bounds[0]) | (abs(z2) >= bounds[1]))
    assert rate == pytest.approx(0.05, abs=0.0015)

    result = _look(_frame(PLANNED + 500))
    assert result["analysis"]["sequential"]["interim_looks"][0]["information_fraction"] > 1
    with pytest.raises(ValidationError):
        lan_demets_obf_bounds([0.5, 1.0], spending_time=[1.0])


@pytest.mark.parametrize(
    "overrides",
    [
        {"metric_type": "continuous"},
        {"n_arms": 2},
        {"unit_col": "store"},
        {"alternative": "greater"},
        {"stopping_rule": "whenever"},
    ],
)
def test_stopping_rule_limits(overrides):
    base = {
        "stopping_rule": "obrien_fleming",
        "metric_type": "binary",
        "n_arms": 1,
        "unit_col": "user_id",
        "alternative": "two-sided",
    }
    check_stopping_rule(**base)
    with pytest.raises(ValidationError):
        check_stopping_rule(**{**base, **overrides})


def test_sequential_plan_needs_a_sample_size():
    with pytest.raises(ValidationError, match="planned_sample_size"):
        _look(_frame(1000), planned_sample_size=None)


def test_markdown_report_lists_the_looks():
    text = export_report(_look(_frame().iloc[:6000])["report"], "markdown")
    assert "## Interim looks" in text and "| 1 | 0.45 |" in text
