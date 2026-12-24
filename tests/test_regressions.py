"""Regression tests: each one reproduces a wrong result from an earlier version."""

import numpy as np
import pandas as pd
import pytest

from experimentiq.business.impact import estimate_impact
from experimentiq.data_quality.checks import run_quality_checks
from experimentiq.decision.engine import DecisionPolicy, decide
from experimentiq.decision.guardrails import evaluate_guardrails
from experimentiq.design.sample_size import sample_size_binary, sample_size_continuous
from experimentiq.exceptions import ValidationError
from experimentiq.frequentist.equivalence import non_inferiority, tost_equivalence
from experimentiq.frequentist.proportions import two_proportion_ztest
from experimentiq.pipeline import analyze_experiment
from experimentiq.randomization.srm import sample_ratio_mismatch
from experimentiq.sequential.monitor import sequential_monitor
from experimentiq.simulation.generator import generate_experiment

SIGNIFICANT_POSITIVE = {"p_value": 0.001, "estimate": 0.03, "ci": {"low": 0.015, "high": 0.045}}
VALID = {"blocks_decision": False, "passed": True}


# --- Sequential monitoring -------------------------------------------------


def test_sequential_harm_is_not_reported_as_efficacy():
    result = sequential_monitor(
        [
            {
                "n_control": 2000,
                "n_treatment": 2000,
                "conversions_control": 300,
                "conversions_treatment": 200,
            }
        ],
        planned_n_total=8000,
    )
    assert result["decision"] == "STOP_HARM"
    assert result["interim_looks"][0]["z"] < 0


def test_sequential_positive_crossing_is_efficacy():
    result = sequential_monitor(
        [
            {
                "n_control": 2000,
                "n_treatment": 2000,
                "conversions_control": 200,
                "conversions_treatment": 300,
            }
        ],
        planned_n_total=8000,
    )
    assert result["decision"] == "STOP_EFFICACY"


def test_sequential_rejects_overrun_and_non_cumulative_looks():
    look = {
        "n_control": 500,
        "n_treatment": 500,
        "conversions_control": 50,
        "conversions_treatment": 50,
    }
    with pytest.raises(ValidationError):
        sequential_monitor([look], planned_n_total=800)
    with pytest.raises(ValidationError):
        sequential_monitor([look, look], planned_n_total=4000)


def test_decision_maps_sequential_harm_to_stop_for_harm():
    decision = decide(
        quality=VALID,
        frequentist={"p_value": 0.001, "estimate": -0.03},
        bayesian=None,
        guardrails=[],
        planned_sample_size=8000,
        observed_sample_size=4000,
        sequential={"decision": "STOP_HARM"},
    )
    assert decision.label.value == "STOP_FOR_HARM"


# --- Business impact --------------------------------------------------------


def test_revenue_lift_is_not_multiplied_by_revenue_per_conversion():
    impact = estimate_impact(
        0.23, 0.1, 0.36, monthly_users=100_000, revenue_per_conversion=25, metric_type="revenue"
    )
    assert impact["base"]["incremental_revenue"] == pytest.approx(0.23 * 100_000 * 12)
    assert impact["base"]["incremental_conversions"] is None


def test_binary_lift_uses_revenue_per_conversion():
    impact = estimate_impact(0.02, 0.01, 0.03, monthly_users=10_000, revenue_per_conversion=20)
    assert impact["base"]["incremental_conversions"] == pytest.approx(0.02 * 10_000 * 12)
    assert impact["base"]["incremental_revenue"] == pytest.approx(0.02 * 10_000 * 12 * 20)


def test_non_monetary_metric_has_no_revenue_without_unit_value():
    impact = estimate_impact(0.4, 0.1, 0.7, monthly_users=1000, metric_type="count")
    assert impact["base"]["incremental_revenue"] is None
    assert impact["base"]["incremental_units"] == pytest.approx(0.4 * 1000 * 12)


# --- Quality checks and SRM -------------------------------------------------


def test_single_variant_dataset_is_blocked():
    frame = generate_experiment(n_users=300, seed=3)
    frame["variant"] = "control"
    result = run_quality_checks(frame)
    assert result["passed"] is False
    assert "insufficient_variants" in result["blocking_checks"]


def test_planned_arm_with_zero_units_is_blocked():
    frame = generate_experiment(n_users=300, seed=3)
    frame["variant"] = "control"
    result = run_quality_checks(frame, expected_allocation={"control": 0.5, "treatment": 0.5})
    assert "sample_ratio_mismatch" in result["blocking_checks"]


def test_unexpected_variant_labels_block_instead_of_crashing():
    frame = generate_experiment(n_users=300, seed=3)
    frame["variant"] = frame["variant"].str.capitalize()
    result = run_quality_checks(frame, expected_allocation={"control": 0.5, "treatment": 0.5})
    assert "unexpected_variants" in result["blocking_checks"]


def test_unequal_planned_allocation_does_not_trigger_srm():
    frame = generate_experiment(n_users=4000, seed=3, allocation=0.7)
    planned = run_quality_checks(frame, expected_allocation={"control": 0.3, "treatment": 0.7})
    assert "sample_ratio_mismatch" not in planned["blocking_checks"]


def test_srm_mapping_mismatch_raises_validation_error():
    with pytest.raises(ValidationError):
        sample_ratio_mismatch({"Control": 50, "Treatment": 50}, {"control": 0.5, "treatment": 0.5})


def test_quality_checks_skip_absent_optional_columns():
    frame = pd.DataFrame(
        {
            "user_id": [f"u{i}" for i in range(40)],
            "variant": ["control", "treatment"] * 20,
            "converted": [0, 1] * 20,
        }
    )
    result = run_quality_checks(frame)
    assert result["passed"] is True


# --- Synthetic Simpson scenario ---------------------------------------------


def test_simpson_scenario_labels_match_generated_outcomes():
    frame = generate_experiment(n_users=200_000, scenario="simpson", seed=1)
    grouped = (
        frame.groupby(["device_type", "variant"])["converted"]
        .agg(["mean", "var", "size"])
        .unstack()
    )
    diff = grouped["mean"]["treatment"] - grouped["mean"]["control"]
    se = np.sqrt(
        grouped["var"]["treatment"] / grouped["size"]["treatment"]
        + grouped["var"]["control"] / grouped["size"]["control"]
    )
    pooled = frame.groupby("variant")["converted"].mean()
    # Every within-device effect is consistent with the true +0.01 ...
    assert np.all(np.abs(diff - 0.01) < 4 * se)
    # ... while the pooled comparison is reversed by the device confounding.
    assert pooled["treatment"] < pooled["control"]
    assert frame.attrs["ground_truth_effect"] == 0.01


# --- Binary tests with missing values ---------------------------------------


def test_ztest_drops_missing_outcomes():
    result = two_proportion_ztest([0, 1, np.nan, 1, 0, 0, 1, 0], [1, 1, 0, 1, 1, 0, 1, 1])
    assert np.isfinite(result.estimate)
    assert result.n_control == 7
    assert result.estimate == pytest.approx(6 / 8 - 3 / 7)


# --- Equivalence / non-inferiority ------------------------------------------


def test_tost_reports_one_minus_two_alpha_interval():
    rng = np.random.default_rng(0)
    c, t = rng.normal(0, 1, 500), rng.normal(0, 1, 500)
    result = tost_equivalence(c, t, margin=0.2, alpha=0.05)
    assert result.ci is not None and result.ci.level == pytest.approx(0.90)
    inside = result.ci.low > -0.2 and result.ci.high < 0.2
    assert result.extras["equivalent"] is inside


def test_non_inferiority_interval_depends_on_alpha():
    rng = np.random.default_rng(1)
    c, t = rng.normal(0, 1, 400), rng.normal(0, 1, 400)
    wide = non_inferiority(c, t, margin=0.2, alpha=0.01)
    narrow = non_inferiority(c, t, margin=0.2, alpha=0.05)
    assert wide.ci.level == pytest.approx(0.98) and narrow.ci.level == pytest.approx(0.90)
    assert (wide.ci.high - wide.ci.low) > (narrow.ci.high - narrow.ci.low)
    assert narrow.extras["non_inferior"] is bool(narrow.ci.low > -0.2)


def test_non_inferiority_zero_variance_is_decided_by_the_margin():
    result = non_inferiority(np.ones(10), np.ones(10), margin=0.1)
    assert result.p_value == 0.0 and result.extras["non_inferior"] is True


# --- Sample size ------------------------------------------------------------


def test_zero_relative_mde_is_a_validation_error():
    with pytest.raises(ValidationError):
        sample_size_binary(0.1, mde_relative=0.0)


def test_multi_arm_sample_size_applies_bonferroni():
    two_arm = sample_size_binary(0.1, mde_absolute=0.02)
    three_arm = sample_size_binary(0.1, mde_absolute=0.02, n_variants=3)
    assert three_arm["alpha_per_comparison"] == pytest.approx(0.025)
    assert three_arm["n_control"] > two_arm["n_control"]
    cont = sample_size_continuous(10, 2, mde_absolute=0.5, n_variants=4)
    assert cont["multiplicity_correction"] == "bonferroni"


# --- Decision preconditions -------------------------------------------------


@pytest.mark.parametrize(
    ("kwargs", "code"),
    [
        ({"preregistered": False}, "NOT_PREREGISTERED"),
        ({"policy": DecisionPolicy()}, "NO_PRACTICAL_THRESHOLD"),
        ({"planned_sample_size": None}, "NO_PLANNED_SAMPLE_SIZE"),
        ({"planned_sample_size": 0}, "NO_PLANNED_SAMPLE_SIZE"),
    ],
)
def test_ship_requires_preregistered_threshold_and_plan(kwargs, code):
    base = {
        "quality": VALID,
        "frequentist": SIGNIFICANT_POSITIVE,
        "bayesian": None,
        "guardrails": [],
        "planned_sample_size": 100,
        "observed_sample_size": 200,
        "policy": DecisionPolicy(minimum_practical_effect=0.01),
        "preregistered": True,
    }
    assert decide(**base).label.value == "SHIP"
    decision = decide(**{**base, **kwargs})
    assert decision.label.value == "INCONCLUSIVE"
    assert code in decision.reason_codes


def test_interim_stop_uses_boundary_not_fixed_horizon_p_value():
    decision = decide(
        quality=VALID,
        frequentist={"p_value": 0.01, "estimate": 0.03, "ci": {"low": 0.012, "high": 0.05}},
        bayesian=None,
        guardrails=[],
        planned_sample_size=8000,
        observed_sample_size=4000,
        policy=DecisionPolicy(minimum_practical_effect=0.01),
        sequential={"decision": "STOP_FUTILITY"},
        preregistered=True,
    )
    assert decision.label.value != "SHIP"


# --- Guardrails computed from data ------------------------------------------


def test_guardrails_detect_harm_and_respect_direction():
    rng = np.random.default_rng(4)
    units = pd.DataFrame(
        {
            "variant": ["control"] * 2000 + ["treatment"] * 2000,
            "sessions": np.r_[rng.normal(5, 1, 2000), rng.normal(4, 1, 2000)],
            "latency": np.r_[rng.normal(100, 5, 2000), rng.normal(99, 5, 2000)],
        }
    )
    results = evaluate_guardrails(
        units,
        [
            {"metric": "sessions", "margin": 0.2},
            {"metric": "latency", "margin": 2.0, "higher_is_better": False},
            {"metric": "missing_col", "margin": 1.0},
        ],
    )
    sessions, latency, missing = results
    assert sessions["harm"] is True and sessions["non_inferior"] is False
    assert latency["non_inferior"] is True and latency["harm"] is False
    assert latency["estimate"] < 0
    assert missing["non_inferior"] is False and "error" in missing


# --- End-to-end pipeline ----------------------------------------------------


DEMO_N = 13380  # sample_size_binary(0.10, mde_absolute=0.015)["n_total"]


def _pipeline_config(**overrides):
    config = {
        "name": "test",
        "primary_metric": "converted",
        "metric_type": "binary",
        "planned_sample_size": DEMO_N,
        "minimum_practical_effect": 0.01,
        "expected_allocation": {"control": 0.5, "treatment": 0.5},
        "preregistered": True,
    }
    config.update(overrides)
    return config


def test_pipeline_revenue_impact_is_per_user_revenue():
    frame = generate_experiment(n_users=4000, seed=5, scenario="positive")
    result = analyze_experiment(
        frame,
        experiment=_pipeline_config(
            primary_metric="revenue",
            metric_type="revenue",
            minimum_practical_effect=0.1,
            monthly_users=100_000,
            revenue_per_conversion=25,
            planned_sample_size=4000,
        ),
    )
    lift = result["analysis"]["frequentist"]["estimate"]
    assert result["impact"]["base"]["incremental_revenue"] == pytest.approx(lift * 100_000 * 12)


def test_pipeline_ignores_injected_guardrail_results():
    frame = generate_experiment(n_users=3000, seed=42, absolute_effect=0.025, scenario="positive")
    result = analyze_experiment(
        frame,
        experiment=_pipeline_config(guardrail_results=[{"harm": True}], planned_sample_size=3000),
    )
    assert result["decision"]["label"] != "STOP_FOR_HARM"
    assert result["analysis"]["guardrails"] == []


def test_pipeline_without_preregistration_never_ships():
    frame = generate_experiment(n_users=DEMO_N, seed=42, absolute_effect=0.025, scenario="positive")
    shipped = analyze_experiment(frame, experiment=_pipeline_config())
    exploratory = analyze_experiment(frame, experiment=_pipeline_config(preregistered=False))
    assert shipped["decision"]["label"] == "SHIP"
    assert exploratory["decision"]["label"] == "INCONCLUSIVE"
    assert "NOT_PREREGISTERED" in exploratory["decision"]["reason_codes"]


def test_pipeline_single_variant_returns_invalid_not_crash():
    frame = generate_experiment(n_users=300, seed=3)
    frame["variant"] = "control"
    result = analyze_experiment(frame, experiment=_pipeline_config())
    assert result["decision"]["label"] == "INVALID_EXPERIMENT"
    assert result["analysis"]["frequentist"] is None


def test_pipeline_reports_ignored_variants():
    frame = generate_experiment(n_users=900, seed=8, n_variants=3)
    result = analyze_experiment(
        frame,
        experiment=_pipeline_config(expected_allocation=None, planned_sample_size=600),
    )
    assert result["analysis"]["ignored_variants"] == ["treatment2"]
    assert result["analysis"]["warnings"]


def test_pipeline_cluster_randomization_uses_cluster_units():
    rng = np.random.default_rng(11)
    clusters = np.repeat(np.arange(60), 25)
    cluster_variant = np.where(rng.random(60) < 0.5, "treatment", "control")
    frame = pd.DataFrame(
        {
            "user_id": [f"u{i}" for i in range(clusters.size)],
            "cluster_id": clusters.astype(str),
            "variant": cluster_variant[clusters],
            "converted": rng.binomial(1, 0.1, clusters.size),
        }
    )
    result = analyze_experiment(
        frame,
        experiment=_pipeline_config(randomization_unit="cluster_id", expected_allocation=None),
    )
    freq = result["analysis"]["frequentist"]
    assert freq["method"] == "cluster_delta_method"
    assert freq["n_control"] + freq["n_treatment"] == 60


def test_pipeline_ratio_metric_uses_delta_method():
    rng = np.random.default_rng(12)
    n = 800
    frame = pd.DataFrame(
        {
            "user_id": [f"u{i}" for i in range(n)],
            "variant": np.where(rng.random(n) < 0.5, "treatment", "control"),
            "ratio_denominator": rng.integers(1, 6, n),
        }
    )
    frame["ratio_numerator"] = rng.binomial(frame["ratio_denominator"], 0.3)
    result = analyze_experiment(
        frame,
        experiment=_pipeline_config(
            primary_metric="clicks_per_session",
            metric_type="ratio",
            expected_allocation=None,
            planned_sample_size=800,
        ),
    )
    assert result["analysis"]["frequentist"]["method"] == "delta_method_ratio"


# --- O'Brien-Fleming boundaries ---------------------------------------------


def test_obf_boundaries_match_standard_software_convention():
    """Regression: the spending function used alpha (not alpha/2) per side.

    Two-sided symmetric Lan-DeMets O'Brien-Fleming designs spend alpha/2 per
    side (gsDesign sfLDOF, rpact asOF, SAS SEQDESIGN). Values for 5 and 3
    equally spaced looks at alpha = 0.05.
    """
    from experimentiq.sequential.obrien_fleming import lan_demets_obf_bounds

    five = lan_demets_obf_bounds([0.2, 0.4, 0.6, 0.8, 1.0])["z_boundaries"]
    assert five == pytest.approx([4.877, 3.357, 2.680, 2.290, 2.031], abs=1e-3)
    three = lan_demets_obf_bounds([1 / 3, 2 / 3, 1.0])["z_boundaries"]
    assert three == pytest.approx([3.710, 2.511, 1.993], abs=1e-3)


@pytest.mark.parametrize(("looks", "constant"), [(2, 2.178), (3, 2.289), (4, 2.361), (5, 2.413)])
def test_integrator_reproduces_classical_pocock_constants(looks, constant):
    """Pocock (1977) constants give overall two-sided alpha = 0.05."""
    from experimentiq.sequential.obrien_fleming import boundary_crossing_probability

    fractions = [k / looks for k in range(1, looks + 1)]
    assert boundary_crossing_probability(fractions, [constant] * looks) == pytest.approx(
        0.05, abs=5e-4
    )


@pytest.mark.parametrize(("looks", "constant"), [(2, 1.977), (3, 2.004), (4, 2.024), (5, 2.040)])
def test_integrator_reproduces_classical_obrien_fleming_constants(looks, constant):
    """O'Brien-Fleming (1979) boundaries C * sqrt(K / k) give alpha = 0.05."""
    from experimentiq.sequential.obrien_fleming import boundary_crossing_probability

    fractions = [k / looks for k in range(1, looks + 1)]
    bounds = [constant * np.sqrt(looks / k) for k in range(1, looks + 1)]
    assert boundary_crossing_probability(fractions, bounds) == pytest.approx(0.05, abs=5e-4)


def test_obf_boundaries_control_overall_type_i_error():
    from experimentiq.sequential.obrien_fleming import lan_demets_obf_bounds

    t = np.array([0.2, 0.45, 0.7, 1.0])
    b = np.array(lan_demets_obf_bounds(list(t))["z_boundaries"])
    rng = np.random.default_rng(0)
    n = 400_000
    scores = (rng.normal(size=(n, t.size)) * np.sqrt(np.diff(np.r_[0, t]))).cumsum(axis=1)
    rejected = (np.abs(scores / np.sqrt(t)) >= b).any(axis=1).mean()
    assert abs(rejected - 0.05) < 4 * np.sqrt(0.05 * 0.95 / n)


# --- Stratified assignment --------------------------------------------------


def test_stratified_block_assignment_balances_every_stratum():
    from experimentiq.randomization.assignment import stratified_block_assignment

    ids = [f"u{i}" for i in range(203)]
    strata = {uid: f"s{i % 4}" for i, uid in enumerate(ids)}
    out = stratified_block_assignment(ids, strata, ["control", "treatment"], [0.5, 0.5], seed=3)
    counts = out.groupby("stratum")["variant"].value_counts().unstack()
    assert (counts["treatment"] - counts["control"]).abs().max() <= 1
    again = stratified_block_assignment(ids, strata, ["control", "treatment"], [0.5, 0.5], seed=3)
    assert out.equals(again)


def test_posterior_grid_covers_posterior_mass_not_unit_interval():
    from experimentiq.bayesian.binary import beta_binomial_ab

    grid = beta_binomial_ab(646, 6670, 859, 6710)["posterior_grid"]
    assert 0.05 < grid["x"][0] < grid["x"][-1] < 0.2
    assert max(grid["control"]) > 50


# --- Further edge cases -----------------------------------------------------


def test_ratio_metric_allows_units_with_zero_denominator():
    """Regression: users with zero orders made revenue-per-order unanalysable."""
    from experimentiq.frequentist.ratio import delta_method_ratio

    rng = np.random.default_rng(4)
    den_c, den_t = rng.poisson(1.0, 3000), rng.poisson(1.0, 3000)
    num_c, num_t = rng.gamma(2.0, 10.0, 3000) * den_c, rng.gamma(2.0, 11.0, 3000) * den_t
    assert (den_c == 0).any()
    result = delta_method_ratio(num_c, den_c, num_t, den_t)
    assert result.estimate == pytest.approx(num_t.sum() / den_t.sum() - num_c.sum() / den_c.sum())
    assert 0 < result.p_value < 1
    with pytest.raises(ValidationError):
        delta_method_ratio(np.zeros(3), np.zeros(3), np.ones(3), np.ones(3))


def test_ratio_zero_standard_error_with_difference_is_significant():
    """Regression: se == 0 with a non-zero difference returned p = 1."""
    from experimentiq.frequentist.ratio import delta_method_ratio

    num, den = np.array([1.0, 2.0, 3.0]), np.array([1.0, 2.0, 3.0])
    result = delta_method_ratio(num, den, 2 * num, den)
    assert result.p_value == 0.0
    assert result.statistic is None


def test_sample_size_total_equals_the_sum_of_arms():
    """Regression: n_total was one less than n_control + n_treatment."""
    for mde in (0.02, 0.03, 0.017):
        design = sample_size_binary(0.10, mde_absolute=mde)
        assert design["n_total"] == design["n_control"] + design["n_treatment"]
    unequal = sample_size_binary(0.10, mde_absolute=0.02, allocation=0.3)
    assert unequal["n_total"] == unequal["n_control"] + unequal["n_treatment"]


def test_regression_adjustment_ignores_other_arms():
    """Regression: a third arm was silently coded as control."""
    from experimentiq.variance_reduction.regression import regression_adjust

    rng = np.random.default_rng(1)
    n = 3000
    frame = pd.DataFrame(
        {
            "variant": np.repeat(["control", "treatment", "treatment2"], n),
            "x": rng.normal(size=3 * n),
        }
    )
    frame["y"] = (
        frame["x"]
        + np.select(
            [frame["variant"] == "treatment", frame["variant"] == "treatment2"], [0.5, 3.0], 0.0
        )
        + rng.normal(scale=0.5, size=3 * n)
    )
    result = regression_adjust(frame, "y", ["x"])
    assert result["n"] == 2 * n
    assert result["estimate"] == pytest.approx(0.5, abs=0.05)


def test_sequential_final_look_without_crossing_is_not_continue():
    """Regression: reaching the maximum sample size still said CONTINUE."""
    result = sequential_monitor(
        [
            {
                "n_control": 500,
                "n_treatment": 500,
                "conversions_control": 50,
                "conversions_treatment": 55,
            },
            {
                "n_control": 1000,
                "n_treatment": 1000,
                "conversions_control": 100,
                "conversions_treatment": 112,
            },
        ],
        planned_n_total=2000,
        futility_z=None,
    )
    assert result["decision"] == "FINAL_NO_CROSSING"


def test_final_sequential_look_uses_boundary_not_fixed_horizon_p_value():
    """Regression: at the last look p < 0.05 counted even below the boundary.

    With two looks the final O'Brien-Fleming boundary is about 1.98, so
    z = 1.97 has p = 0.049 but does not reject.
    """
    decision = decide(
        quality=VALID,
        frequentist={"p_value": 0.049, "estimate": 0.03, "ci": {"low": 0.0001, "high": 0.06}},
        bayesian=None,
        guardrails=[],
        planned_sample_size=2000,
        observed_sample_size=2000,
        policy=DecisionPolicy(minimum_practical_effect=0.0),
        sequential={"decision": "FINAL_NO_CROSSING"},
        preregistered=True,
    )
    assert decision.label.value != "SHIP"


def test_pipeline_invents_no_business_assumptions():
    """Regression: 100,000 monthly users and $25 per conversion were assumed."""
    frame = generate_experiment(n_users=DEMO_N, seed=11, scenario="positive", absolute_effect=0.025)
    result = analyze_experiment(frame, experiment=_pipeline_config())
    assert result["impact"] is None
    assert any("monthly_users" in w for w in result["analysis"]["warnings"])
    assert "revenue" not in result["decision"]["explanation"].lower()
    with_traffic = analyze_experiment(frame, experiment=_pipeline_config(monthly_users=50_000))
    assert with_traffic["impact"]["base"]["incremental_revenue"] is None


def test_pipeline_uses_preregistered_one_sided_alternative():
    """Regression: a one-sided plan was analysed two-sided (underpowered)."""
    frame = generate_experiment(n_users=DEMO_N, seed=11, scenario="positive", absolute_effect=0.025)
    two = analyze_experiment(frame, experiment=_pipeline_config())["analysis"]["frequentist"]
    one = analyze_experiment(frame, experiment=_pipeline_config(alternative="greater"))["analysis"][
        "frequentist"
    ]
    assert one["alternative"] == "greater"
    assert one["p_value"] == pytest.approx(two["p_value"] / 2)
    with pytest.raises(ValidationError, match="pre-registered direction"):
        analyze_experiment(frame, experiment=_pipeline_config(alternative="less"))


@pytest.mark.parametrize("alternative", ["greater", "two-sided"])
def test_reported_interval_agrees_with_the_test(alternative):
    """Regression: one-sided tests reported a two-sided 1 - alpha interval."""
    from experimentiq.frequentist.continuous import welch_ttest
    from experimentiq.frequentist.proportions import two_proportion_ztest_counts

    rng = np.random.default_rng(2)
    for seed in range(40):
        conv_t = 100 + seed
        z = two_proportion_ztest_counts(100, 1000, conv_t, 1000, alternative=alternative)
        assert (z.p_value < 0.05) == (z.ci.low > 0)
        x, y = rng.normal(0, 1, 300), rng.normal(seed / 200, 1, 300)
        w = welch_ttest(x, y, alternative=alternative)
        assert (w.p_value < 0.05) == (w.ci.low > 0)


def test_cuped_flags_a_covariate_that_treatment_moved():
    """A post-treatment covariate with an innocent name is detected by imbalance."""
    from experimentiq.variance_reduction.cuped import cuped_adjust

    rng = np.random.default_rng(8)
    n = 4000
    variant = np.where(rng.random(n) < 0.5, "treatment", "control")
    y = rng.normal(10, 2, n) + (variant == "treatment") * 1.0
    frame = pd.DataFrame({"variant": variant, "y": y, "prior_spend": y + rng.normal(0, 0.5, n)})
    flagged = cuped_adjust(frame, outcome="y", covariate="prior_spend")
    assert flagged["warning"] and flagged["covariate_balance_p_value"] < 0.001
    frame["true_pre"] = rng.normal(10, 2, n)
    assert cuped_adjust(frame, outcome="y", covariate="true_pre")["warning"] is None


def test_power_curve_respects_one_sided_design():
    from experimentiq.design.power import power_curve_binary

    design = sample_size_binary(0.10, mde_absolute=0.02, alternative="greater")
    curve = power_curve_binary(
        0.10, design["n_control"], design["n_treatment"], [0.02], alternative="greater"
    )
    assert curve[0]["power"] == pytest.approx(0.80, abs=0.01)
