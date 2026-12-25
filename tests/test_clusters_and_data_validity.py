"""BUG-006 (engine), BUG-007 and BUG-008: units, looks and data that inference relies on."""

import numpy as np
import pandas as pd
import pytest

from experimentiq.decision.guardrails import evaluate_guardrails
from experimentiq.exceptions import ValidationError
from experimentiq.pipeline import analyze_experiment
from experimentiq.sequential.monitor import sequential_monitor


def _label(frame: pd.DataFrame, plan: dict) -> tuple[str, list[str]]:
    decision = analyze_experiment(frame, experiment=plan)["decision"]
    return decision["label"], decision["reason_codes"]


# Interim looks


def _binary(x_c, n_c, x_t, n_t, **columns) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "user_id": np.arange(n_c + n_t),
            "variant": ["control"] * n_c + ["treatment"] * n_t,
            "converted": [1] * x_c + [0] * (n_c - x_c) + [1] * x_t + [0] * (n_t - x_t),
            **columns,
        }
    )


SEQUENTIAL = {
    "stopping_rule": "obrien_fleming",
    "planned_sample_size": 4000,
    "minimum_practical_effect": 0.01,
    "preregistered": True,
}


def test_guardrails_at_an_interim_look_use_the_level_of_that_look():
    """p is about 0.03: enough at a single analysis, not at half of the information."""
    rng = np.random.default_rng(1)
    noise = rng.normal(0, 1, 2000)
    noise[:1000] -= noise[:1000].mean()
    noise[1000:] -= noise[1000:].mean()
    frame = _binary(100, 1000, 200, 1000, latency=10 + noise)
    guardrail = {"metric": "latency", "margin": 0.085, "higher_is_better": False}
    fixed = analyze_experiment(
        frame,
        experiment={
            **SEQUENTIAL,
            "stopping_rule": "fixed_horizon",
            "planned_sample_size": 2000,
            "guardrails": [guardrail],
        },
    )
    assert fixed["decision"]["label"] == "SHIP"
    interim = analyze_experiment(frame, experiment={**SEQUENTIAL, "guardrails": [guardrail]})
    row = interim["analysis"]["guardrails"][0]
    assert row["alpha"] < 0.01
    assert interim["analysis"]["sequential"]["decision"] == "STOP_EFFICACY"
    assert interim["decision"]["label"] != "SHIP"
    assert "GUARDRAIL_NON_INFERIORITY_FAILED" in interim["decision"]["reason_codes"]


def test_engine_rejects_a_look_after_a_stop():
    stopped = analyze_experiment(_binary(100, 1000, 200, 1000), experiment=SEQUENTIAL)
    first = stopped["analysis"]["sequential"]["current_look"]
    with pytest.raises(ValidationError, match="stopped at look 1"):
        analyze_experiment(
            _binary(150, 1500, 260, 1500), experiment=SEQUENTIAL, prior_looks=[first]
        )


def test_engine_rejects_shrinking_arms_and_falling_conversions():
    first = {
        "n_control": 1000, "n_treatment": 1000,
        "conversions_control": 100, "conversions_treatment": 110,
    }  # fmt: skip
    for counts in [(100, 990, 120, 1100), (60, 1500, 260, 1500)]:
        with pytest.raises(ValidationError):
            analyze_experiment(_binary(*counts), experiment=SEQUENTIAL, prior_looks=[first])
        look = dict(
            zip(
                ("conversions_control", "n_control", "conversions_treatment", "n_treatment"),
                counts,
                strict=True,
            )
        )
        with pytest.raises(ValidationError):
            sequential_monitor([first, look], 4000)


# BUG-007: clusters


def _clusters(rng, n_clusters=40, cluster_sd=0.15, effect=0.0, sizes=(20, 80)) -> pd.DataFrame:
    size = rng.integers(*sizes, n_clusters)
    store = np.repeat(np.arange(n_clusters), size)
    arm = np.where(store % 2 == 0, "control", "treatment")
    shift = np.repeat(rng.normal(0, cluster_sd, n_clusters), size)
    return pd.DataFrame(
        {
            "user_id": np.arange(store.size),
            "store": store,
            "variant": arm,
            "converted": rng.binomial(1, 0.3, store.size),
            "latency": 1 + shift + rng.normal(0, 0.3, store.size) + effect * (arm == "treatment"),
        }
    )


CLUSTER_PLAN = {
    "randomization_unit": "store",
    "guardrails": [{"metric": "latency", "margin": 0.05, "higher_is_better": False}],
    "planned_sample_size": 20,
    "minimum_practical_effect": 0.01,
    "preregistered": True,
}


def test_cluster_guardrail_counts_clusters_not_users():
    frame = _clusters(np.random.default_rng(1))
    result = analyze_experiment(frame, experiment=CLUSTER_PLAN)["analysis"]
    guardrail = result["guardrails"][0]
    assert guardrail["n_control"] == guardrail["n_treatment"] == 20
    assert guardrail["unit"] == "store"
    users = evaluate_guardrails(frame, CLUSTER_PLAN["guardrails"])[0]
    assert guardrail["estimate"] == pytest.approx(users["estimate"])
    width = guardrail["ci"]["high"] - guardrail["ci"]["low"]
    assert width > 3 * (users["ci"]["high"] - users["ci"]["low"])


def test_cluster_guardrail_error_rate():
    """At a true difference equal to the margin, 5% of guardrails may pass."""
    rng = np.random.default_rng(7)
    spec = CLUSTER_PLAN["guardrails"]
    runs = 600
    clustered = naive = 0
    for _ in range(runs):
        frame = _clusters(rng, effect=0.05)
        clustered += evaluate_guardrails(frame, spec, cluster_col="store")[0]["non_inferior"]
        naive += evaluate_guardrails(frame, spec)[0]["non_inferior"]
    assert clustered / runs < 0.08  # three standard errors above 5%
    assert naive / runs > 0.20


def test_cluster_estimate_matches_a_cluster_robust_regression():
    """Reference: OLS with cluster-robust (CR1) errors in statsmodels."""
    import statsmodels.api as sm

    frame = _clusters(np.random.default_rng(3), n_clusters=200)
    row = evaluate_guardrails(frame, CLUSTER_PLAN["guardrails"], cluster_col="store")[0]
    x = sm.add_constant((frame["variant"] == "treatment").astype(float))
    fit = sm.OLS(frame["latency"], x).fit(
        cov_type="cluster", cov_kwds={"groups": frame["store"].to_numpy()}
    )
    half_width = (row["ci"]["high"] - row["ci"]["low"]) / 2
    assert row["estimate"] == pytest.approx(fit.params["variant"])
    assert half_width / 1.6526 == pytest.approx(fit.bse["variant"], rel=0.02)


def test_few_clusters_cannot_ship():
    rng = np.random.default_rng(2)
    frame = _clusters(rng, n_clusters=6)
    frame["converted"] = np.where(frame["variant"] == "treatment", rng.random(len(frame)) < 0.6, 0)
    label, reasons = _label(
        frame.astype({"converted": int}),
        {**CLUSTER_PLAN, "guardrails": [], "planned_sample_size": 6},
    )
    assert label != "SHIP"
    assert "NORMAL_APPROXIMATION_NOT_VALID" in reasons


def test_missing_cluster_identifier_blocks():
    frame = _clusters(np.random.default_rng(1)).astype({"store": object})
    frame.loc[:30, "store"] = None
    label, reasons = _label(frame, CLUSTER_PLAN)
    assert label == "INVALID_EXPERIMENT"
    assert "missing_randomization_unit" in reasons


def test_user_ids_that_repeat_in_other_clusters_block():
    """Numbering users from 0 in every store would merge different people."""
    frame = _clusters(np.random.default_rng(1))
    frame["user_id"] = frame.groupby("store").cumcount()
    label, reasons = _label(frame, CLUSTER_PLAN)
    assert label == "INVALID_EXPERIMENT"
    assert "users_in_several_clusters" in reasons


def test_clustered_ratio_metric():
    rng = np.random.default_rng(4)
    frame = _clusters(rng)
    visits = rng.poisson(3, len(frame)) + 1
    rate = np.where(frame["variant"] == "treatment", 0.35, 0.2)
    frame["ratio_numerator"], frame["ratio_denominator"] = rng.binomial(visits, rate), visits
    plan = {**CLUSTER_PLAN, "primary_metric": "ctr", "metric_type": "ratio", "guardrails": []}
    result = analyze_experiment(frame, experiment=plan)
    test = result["analysis"]["frequentist"]
    totals = frame.groupby("variant")[["ratio_numerator", "ratio_denominator"]].sum()
    rates = totals["ratio_numerator"] / totals["ratio_denominator"]
    assert test["estimate"] == pytest.approx(rates["treatment"] - rates["control"])
    assert test["n_control"] == 20
    assert result["decision"]["label"] == "SHIP"


# BUG-008: data


def _ratio(n=4000) -> pd.DataFrame:
    rng = np.random.default_rng(5)
    variant = np.where(np.arange(n) % 2, "treatment", "control")
    visits = rng.poisson(3, n) + 1.0
    clicks = rng.binomial(visits.astype(int), np.where(variant == "control", 0.2, 0.3))
    return pd.DataFrame(
        {
            "user_id": np.arange(n),
            "variant": variant,
            "ratio_numerator": clicks.astype(float),
            "ratio_denominator": visits,
        }
    )


RATIO_PLAN = {
    "primary_metric": "ctr",
    "metric_type": "ratio",
    "planned_sample_size": 4000,
    "minimum_practical_effect": 0.01,
    "preregistered": True,
}


@pytest.mark.parametrize(
    ("column", "value", "check"),
    [
        ("ratio_numerator", np.nan, "missing_values"),
        ("ratio_denominator", np.nan, "missing_values"),
        ("ratio_denominator", -1.0, "invalid_metrics"),
        ("ratio_denominator", np.inf, "infinite_values"),
        ("ratio_numerator", -np.inf, "infinite_values"),
    ],
)
def test_ratio_parts_are_checked(column, value, check):
    assert _label(_ratio(), RATIO_PLAN)[0] == "SHIP"
    frame = _ratio()
    frame.loc[7, column] = value
    label, reasons = _label(frame, RATIO_PLAN)
    assert label == "INVALID_EXPERIMENT"
    assert check in reasons


def test_a_user_with_a_zero_denominator_is_valid():
    frame = _ratio()
    frame.loc[:50, ["ratio_numerator", "ratio_denominator"]] = 0.0
    assert _label(frame, RATIO_PLAN)[0] == "SHIP"
    frame.loc[3, "ratio_numerator"] = 2.0  # clicks without visits
    label, reasons = _label(frame, RATIO_PLAN)
    assert label == "INVALID_EXPERIMENT" and "invalid_metrics" in reasons


def _money(n=4000, effect=2.0) -> pd.DataFrame:
    rng = np.random.default_rng(6)
    variant = np.where(np.arange(n) % 2, "treatment", "control")
    revenue = rng.exponential(10, n) + effect * (variant == "treatment")
    return pd.DataFrame({"user_id": np.arange(n), "variant": variant, "revenue": revenue})


MONEY_PLAN = {
    "primary_metric": "revenue",
    "metric_type": "revenue",
    "planned_sample_size": 4000,
    "minimum_practical_effect": 0.1,
    "preregistered": True,
}


def test_infinite_primary_metric_blocks():
    frame = _money()
    frame.loc[5, "revenue"] = np.inf
    label, reasons = _label(frame, MONEY_PLAN)
    assert label == "INVALID_EXPERIMENT" and "infinite_values" in reasons


def test_missing_outcome_is_not_a_zero():
    frame = _money()
    frame.loc[5, "revenue"] = np.nan
    label, reasons = _label(frame, MONEY_PLAN)
    assert label == "INVALID_EXPERIMENT" and "missing_values" in reasons
    frame.loc[5, "revenue"] = 0.0
    assert _label(frame, MONEY_PLAN)[0] == "SHIP"


def test_repeated_revenue_events_block():
    frame = _money(effect=0.0)
    doubled = pd.concat([frame, frame[frame["variant"] == "treatment"][:600]], ignore_index=True)
    label, reasons = _label(doubled, MONEY_PLAN)
    assert label == "INVALID_EXPERIMENT" and "duplicate_events" in reasons


def test_event_ids_decide_what_a_duplicate_is():
    frame = _money()
    second = frame[:200].copy()  # the same users buy again for the same amount
    both = pd.concat([frame, second], ignore_index=True)
    both["event_id"] = np.arange(len(both))
    assert _label(both, MONEY_PLAN)[0] == "SHIP"
    both["received_at"] = np.arange(len(both))
    both.loc[len(frame) :, "event_id"] = np.arange(200)  # retries of the first events
    label, reasons = _label(both, MONEY_PLAN)
    assert label == "INVALID_EXPERIMENT" and "duplicate_events" in reasons


def test_repeated_rows_do_not_matter_for_a_yes_no_metric():
    frame = _binary(200, 2000, 300, 2000)
    doubled = pd.concat([frame, frame[:300]], ignore_index=True)
    plan = {
        "planned_sample_size": 4000,
        "minimum_practical_effect": 0.01,
        "preregistered": True,
    }
    assert _label(doubled, plan)[0] == "SHIP"


def test_assigned_users_without_data_block():
    """60 of 2,000 lost users pass the SRM test, but the assignment log shows them."""
    frame = _money()
    frame = frame.drop(frame.index[frame["variant"] == "treatment"][:60])
    plan = {**MONEY_PLAN, "planned_sample_size": 3900}
    assert _label(frame, plan)[0] == "SHIP"
    logged = {**plan, "assigned_counts": {"control": 2000, "treatment": 2000}}
    label, reasons = _label(frame, logged)
    assert label == "INVALID_EXPERIMENT" and "missing_assigned_units" in reasons
    complete = {**MONEY_PLAN, "assigned_counts": {"control": 2000, "treatment": 2000}}
    assert _label(_money(), complete)[0] == "SHIP"


def test_guardrail_with_differential_missingness_is_not_evaluated():
    frame = _money()
    frame["latency"] = np.random.default_rng(1).normal(10, 1, len(frame))
    plan = {
        **MONEY_PLAN,
        "guardrails": [{"metric": "latency", "margin": 0.5, "higher_is_better": False}],
    }
    frame.loc[::50, "latency"] = np.nan  # rows 0, 50, ...: control only
    label, reasons = _label(frame, plan)
    assert label != "SHIP" and "GUARDRAIL_NOT_EVALUATED" in reasons

    balanced = frame.assign(latency=np.random.default_rng(1).normal(10, 1, len(frame)))
    balanced.loc[:39, "latency"] = np.nan  # 20 in each arm
    result = analyze_experiment(balanced, experiment=plan)
    guardrail = result["analysis"]["guardrails"][0]
    assert result["decision"]["label"] == "SHIP"
    assert guardrail["n_missing_control"] == guardrail["n_missing_treatment"] == 20
    assert any("latency" in w and "missing" in w for w in result["analysis"]["warnings"])


def test_users_with_an_unfinished_window_block():
    frame = _money()
    start = pd.Timestamp("2026-01-01", tz="UTC")
    frame["assignment_timestamp"] = start + pd.to_timedelta(np.arange(4000) % 14, unit="D")
    frame["event_timestamp"] = frame["assignment_timestamp"] + pd.Timedelta(days=1)
    # The last event is on day 14, so users assigned after day 7 have less than 7 days.
    label, reasons = _label(frame, {**MONEY_PLAN, "observation_window_days": 7})
    assert label == "INVALID_EXPERIMENT" and "incomplete_observation_windows" in reasons
    assert _label(frame, {**MONEY_PLAN, "observation_window_days": 1})[0] == "SHIP"


def test_unplanned_arm_blocks():
    frame = _money()
    frame.loc[:10, "variant"] = "holdout"
    plan = {**MONEY_PLAN, "expected_allocation": {"control": 0.5, "treatment": 0.5}}
    label, reasons = _label(frame, plan)
    assert label == "INVALID_EXPERIMENT" and "unexpected_variants" in reasons
