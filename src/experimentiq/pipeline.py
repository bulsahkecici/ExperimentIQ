"""End-to-end analysis pipeline used by the API and CLI.

The experiment configuration passed in ``experiment`` is expected to be the
frozen pre-registration when one exists. Recognized keys:

- ``primary_metric``, ``metric_type`` (binary, continuous, revenue, count, ratio)
- ``higher_is_better`` (default ``True``; ``False`` for metrics that should
  fall, such as churn, refunds or latency)
- ``control_label``, ``treatment_label``, ``treatment_labels``,
  ``expected_allocation``. With more than one treatment arm (an explicit
  ``treatment_labels`` list, or an allocation with more than two arms), every
  arm is compared with control; p-values are Holm-adjusted and intervals are
  Bonferroni-simultaneous.
- ``randomization_unit`` (defaults to ``user_id``; any other column is treated
  as a cluster and analysed with a cluster-level delta-method estimator)
- ``alpha``, ``alternative`` (``two-sided``, or the one-sided direction of
  improvement: ``greater`` when higher is better, ``less`` when lower is better),
  ``minimum_practical_effect`` (the required improvement, a positive number),
  ``max_expected_loss``
- ``cuped_covariate`` (a pre-treatment column; default ``pre_experiment_revenue``)
- ``planned_sample_size`` (randomization units, all arms), ``preregistered``
- ``stopping_rule``: ``fixed_horizon`` (default) or ``obrien_fleming``. With the
  latter every analysis is a look at the cumulative data and the
  O'Brien-Fleming boundary replaces the p-value in the decision.
- ``information_fractions``: planned looks as shares of the planned sample, such as
  ``[0.5, 1]``; other look times are then rejected (``obrien_fleming`` only)
- ``assigned_counts``: units per arm in the assignment log, to find units that never
  reached the data; ``observation_window_days``: planned follow-up of each user
- ``guardrails``: list of ``{"metric", "margin", "higher_is_better", "aggregation"}``
- ``monthly_users``, ``revenue_per_conversion``, ``value_per_unit``,
  ``gross_margin``, ``implementation_cost``
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import norm

from experimentiq.bayesian.binary import beta_binomial_ab
from experimentiq.bayesian.continuous import revenue_model
from experimentiq.business.impact import estimate_impact
from experimentiq.causal.evaluation import (
    auuc,
    calibration_table,
    policy_value,
    qini_curve,
    uplift_curve,
)
from experimentiq.causal.learners import estimate_cate, estimate_doubly_robust
from experimentiq.data_quality.checks import RATIO_COLUMNS, UNIT_AGGREGATIONS, run_quality_checks
from experimentiq.data_quality.schema import (
    NUMERIC_COLUMNS,
    non_numeric_example,
    normalize_types,
)
from experimentiq.decision.engine import Decision, DecisionPolicy, decide, guardrail_problem
from experimentiq.decision.guardrails import evaluate_guardrails
from experimentiq.exceptions import ExperimentIQError, InsufficientDataError, ValidationError
from experimentiq.frequentist.continuous import welch_ttest
from experimentiq.frequentist.proportions import two_proportion_test, two_proportion_test_counts
from experimentiq.frequentist.ratio import delta_method_ratio
from experimentiq.metrics.aggregation import unit_metrics
from experimentiq.multiple_testing.corrections import holm
from experimentiq.reporting.export import build_report
from experimentiq.segmentation.subgroups import segment_effects
from experimentiq.sequential.monitor import sequential_monitor
from experimentiq.sequential.obrien_fleming import lan_demets_obf_bounds
from experimentiq.sequential.schedule import check_schedule, parse_schedule
from experimentiq.types import DecisionLabel, Interval, TestResult, as_bool
from experimentiq.variance_reduction.cuped import cuped_adjust

SUPPORTED_METRIC_TYPES = {"binary", "continuous", "revenue", "count", "ratio"}
STOPPING_RULES = {"fixed_horizon", "obrien_fleming"}
DEFAULT_COVARIATE = "pre_experiment_revenue"
# A fixed-horizon sample may exceed the plan by this share after results were seen.
MAX_OVERRUN = 0.10


def _optional_float(value: Any) -> float | None:
    return None if value is None or value == "" else float(value)


def check_direction(alternative: str, higher_is_better: bool) -> None:
    """A one-sided test must point in the pre-registered direction of improvement."""
    improvement = "greater" if higher_is_better else "less"
    if alternative not in {"two-sided", improvement}:
        direction = "higher" if higher_is_better else "lower"
        raise ValidationError(
            f"alternative '{alternative}' does not match the pre-registered direction "
            f"({direction} is better); use 'two-sided' or '{improvement}'"
        )


def check_stopping_rule(
    stopping_rule: str, *, metric_type: str, n_arms: int, unit_col: str, alternative: str
) -> None:
    """Group-sequential boundaries cover two-arm, two-sided tests of a user-level rate."""
    if stopping_rule not in STOPPING_RULES:
        raise ValidationError(f"stopping_rule must be one of {sorted(STOPPING_RULES)}")
    if stopping_rule == "obrien_fleming" and (
        metric_type != "binary"
        or n_arms != 1
        or unit_col != "user_id"
        or alternative != "two-sided"
    ):
        raise ValidationError(
            "the obrien_fleming stopping rule needs a binary metric, one treatment arm, "
            "user-level randomization and a two-sided test"
        )


def check_plan(experiment: dict[str, Any], *, n_arms: int) -> None:
    """Reject plans that contradict themselves or can never reach a decision."""
    stopping_rule = str(experiment.get("stopping_rule") or "fixed_horizon")
    metric_type = str(experiment.get("metric_type", "binary"))
    unit_col = str(experiment.get("randomization_unit", "user_id"))
    check_stopping_rule(
        stopping_rule,
        metric_type=metric_type,
        n_arms=n_arms,
        unit_col=unit_col,
        alternative=str(experiment.get("alternative") or "two-sided"),
    )
    schedule = parse_schedule(experiment.get("information_fractions"))
    if schedule is not None and stopping_rule != "obrien_fleming":
        raise ValidationError("information_fractions need the obrien_fleming stopping rule")
    window = _optional_float(experiment.get("observation_window_days"))
    if window is not None and not 0 < window < float("inf"):
        raise ValidationError("observation_window_days must be a positive number")


def check_quality(
    frame: pd.DataFrame,
    experiment: dict[str, Any],
    expected_allocation: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Validity checks for the metrics, units and arms that the plan names."""
    metric = str(experiment.get("primary_metric", "converted"))
    metric_type = str(experiment.get("metric_type", "binary"))
    guardrails = [str(g.get("metric")) for g in experiment.get("guardrails") or []]
    values = [frame[g].dropna() for g in guardrails if g in frame.columns]
    return run_quality_checks(
        frame,
        expected_allocation=expected_allocation or experiment.get("expected_allocation"),
        randomization_unit=str(experiment.get("randomization_unit", "user_id")),
        observation_unit=str(experiment.get("observation_unit", "user_id")),
        primary_metric=None if metric_type == "ratio" else metric,
        binary_metrics=(metric,) if metric_type == "binary" else (),
        ratio=metric_type == "ratio",
        additive=metric_type != "binary" or any(not v.isin([0, 1]).all() for v in values),
        assigned_counts=experiment.get("assigned_counts"),
        observation_window_days=_optional_float(experiment.get("observation_window_days")),
    )


def _require_numeric(frame: pd.DataFrame, *, metric: str, metric_type: str) -> None:
    """Reject text in the metric and in the standard numeric columns."""
    names = [*NUMERIC_COLUMNS] if metric_type == "ratio" else [metric, *NUMERIC_COLUMNS]
    for column in names:
        example = non_numeric_example(frame[column]) if column in frame.columns else None
        if example is None:
            continue
        if column == metric and metric_type == "binary":
            hint = "code the outcome as 1 (happened) and 0 (did not happen)"
        elif column == metric:
            hint = "remove currency signs, units, and other text"
        else:
            hint = "convert it to numbers or leave it unmapped"
        raise ValidationError(
            f"column '{column}' must be numeric; found text such as '{example}'. To fix it, {hint}."
        )


def _unit_aggregations(
    frame: pd.DataFrame, experiment: dict[str, Any], *, metric: str, metric_type: str, unit_col: str
) -> dict[str, str]:
    """Aggregations for the columns the plan names beyond the standard schema."""
    extra: dict[str, str] = {}
    for spec in experiment.get("guardrails") or []:
        column, how = str(spec.get("metric")), spec.get("aggregation")
        if column not in frame.columns or (column in UNIT_AGGREGATIONS and not how):
            continue
        if not pd.api.types.is_numeric_dtype(frame[column]):
            raise ValidationError(f"guardrail column '{column}' must be numeric")
        is_flag = bool(frame[column].dropna().isin([0, 1]).all())
        extra[column] = how or ("max" if is_flag else "mean")
    covariate = str(experiment.get("cuped_covariate"))
    if covariate in frame.columns and covariate not in UNIT_AGGREGATIONS:
        if not pd.api.types.is_numeric_dtype(frame[covariate]):
            raise ValidationError(f"CUPED covariate '{covariate}' must be numeric")
        extra[covariate] = "first"
    if metric_type != "ratio":
        extra[metric] = "max" if metric_type == "binary" else "sum"
    if unit_col != "user_id":
        extra[unit_col] = "first"
    return extra


def _sequential_look(
    freq: TestResult,
    prior_looks: list[dict[str, Any]],
    *,
    planned: int | None,
    alpha: float,
    higher_is_better: bool,
    schedule: list[float] | None = None,
    data_version: str | None = None,
) -> dict[str, Any]:
    """Evaluate the current data as the next look of a group-sequential design.

    ``freq.ci`` is replaced by the repeated confidence interval, whose critical
    value is the boundary at this look, so the interval stays valid when the
    experiment stops early.

    Earlier looks are never recomputed. The new look has to extend them, follow the
    planned schedule, and come before any stop.
    """
    if not planned:
        raise ValidationError("the obrien_fleming stopping rule needs a planned_sample_size")
    look: dict[str, Any] = {
        "n_control": int(freq.n_control),
        "n_treatment": int(freq.n_treatment),
        "conversions_control": round(freq.extras["p_control"] * freq.n_control),
        "conversions_treatment": round(freq.extras["p_treatment"] * freq.n_treatment),
    }
    counts = dict(look)
    if data_version is not None:
        look["data_version"] = data_version

    def _total(row: dict[str, Any]) -> int:
        return int(row["n_control"]) + int(row["n_treatment"])

    # Analysing the same data again repeats a look; it does not add one.
    looks = {_total(row): row for row in prior_looks}
    if any(n > _total(look) for n in looks):
        raise ValidationError(
            f"this dataset has {_total(look)} users but an earlier look had {max(looks)}; "
            "upload the cumulative data"
        )
    same = looks.get(_total(look))
    if same is not None:
        other_file = same.get("data_version", data_version) != data_version
        if other_file or any(same[key] != counts[key] for key in counts):
            raise ValidationError(
                f"an earlier look had the same number of users ({_total(look)}) but other data; "
                "a look cannot be replaced"
            )
    looks[_total(look)] = look
    totals = sorted(looks)
    if schedule is not None:
        check_schedule(totals, schedule, planned)
    result = sequential_monitor(
        [looks[n] for n in totals],
        planned,
        alpha=alpha,
        higher_is_better=higher_is_better,
        allow_overrun=True,
    )
    if result["stop_look"] is not None and result["stop_look"] < len(totals):
        raise ValidationError(
            f"the experiment stopped at look {result['stop_look']}; later data cannot change "
            "that result"
        )
    boundary = result["bounds"]["z_boundaries"][-1]
    nominal = result["bounds"]["nominal_p_boundaries"][-1]
    cells = [look[f"conversions_{arm}"] for arm in ("control", "treatment")]
    cells += [look[f"n_{arm}"] - look[f"conversions_{arm}"] for arm in ("control", "treatment")]
    half_width = boundary * freq.extras["se_unpooled"]
    low, high = freq.estimate - half_width, freq.estimate + half_width
    if min(cells) < 10 or freq.method == "fisher_exact":
        # The unpooled variance is too small when an arm has almost no events, and the
        # normal approximation fails when a small arm meets a large one. Use the interval
        # of the single-look test at the nominal level of this look instead.
        single = two_proportion_test_counts(
            look["conversions_control"],
            look["n_control"],
            look["conversions_treatment"],
            look["n_treatment"],
            alpha=nominal,
        ).ci
        assert single is not None
        low, high = single.low, single.high
    freq.ci = Interval(low, high, 1 - alpha, "repeated_obrien_fleming")
    freq.warnings.append(
        "Group-sequential design: the interval is a repeated confidence interval and the "
        "p-value is descriptive; the boundary decides."
    )
    if schedule is None:
        freq.warnings.append(
            "The plan does not fix the times of the looks. The error rate holds only if they "
            "were not chosen because of earlier results."
        )
    # A guardrail is a one-sided test at alpha that is repeated at every look, so it
    # spends alpha in the same way as one side of the primary test.
    guardrail_bounds = lan_demets_obf_bounds(
        result["bounds"]["information_fractions"],
        alpha=min(2 * alpha, 0.999),
        spending_time=[min(n / planned, 1.0) for n in totals],
    )
    return {
        **result,
        "current_look": look,
        "planned_information_fractions": schedule,
        "guardrail_alpha": float(norm.sf(guardrail_bounds["z_boundaries"][-1])),
    }


def treatment_arms(
    experiment: dict[str, Any],
    control_label: str,
    expected_allocation: dict[str, float] | None,
) -> list[str]:
    """Treatment arms to compare with control, in a stable order."""
    explicit = experiment.get("treatment_labels")
    if explicit:
        arms = [str(a) for a in explicit]
    elif expected_allocation and len(expected_allocation) > 2:
        arms = [str(k) for k in expected_allocation if str(k) != control_label]
    else:
        arms = [str(experiment.get("treatment_label", "treatment"))]
    if control_label in arms:
        raise ValidationError("the control label cannot also be a treatment arm")
    if len(set(arms)) != len(arms):
        raise ValidationError("treatment labels must be unique")
    return arms


def _primary_test(
    units: pd.DataFrame,
    *,
    metric: str,
    metric_type: str,
    unit_col: str,
    control_label: str,
    treatment_label: str,
    alpha: float,
    alternative: str = "two-sided",
) -> tuple[TestResult, pd.DataFrame, pd.DataFrame]:
    """Run the confirmatory test at the randomization unit."""
    if unit_col != "user_id":
        # Cluster randomization: ratio of per-cluster totals with delta-method SE.
        if metric_type == "ratio":
            totals = {"num": ("ratio_numerator", "sum"), "den": ("ratio_denominator", "sum")}
            user_rows = units.dropna(subset=["ratio_numerator", "ratio_denominator"])
        else:
            totals = {"num": (metric, "sum"), "den": (metric, "size")}
            user_rows = units.dropna(subset=[metric])
        clusters = user_rows.groupby(unit_col).agg(variant=("variant", "first"), **totals)
        c = clusters.loc[clusters["variant"] == control_label]
        t = clusters.loc[clusters["variant"] == treatment_label]
        result = delta_method_ratio(
            c["num"].to_numpy(),
            c["den"].to_numpy(),
            t["num"].to_numpy(),
            t["den"].to_numpy(),
            alpha=alpha,
            alternative=alternative,
            clusters=True,
        )
        result.method = "cluster_delta_method"
        result.assumptions.append(f"Clusters ({unit_col}) are the independent randomization units")
        return result, c, t

    control = units.loc[units["variant"] == control_label]
    treatment = units.loc[units["variant"] == treatment_label]
    if metric_type == "ratio":
        control = control.dropna(subset=["ratio_numerator", "ratio_denominator"])
        treatment = treatment.dropna(subset=["ratio_numerator", "ratio_denominator"])
        result = delta_method_ratio(
            control["ratio_numerator"].to_numpy(),
            control["ratio_denominator"].to_numpy(),
            treatment["ratio_numerator"].to_numpy(),
            treatment["ratio_denominator"].to_numpy(),
            alpha=alpha,
            alternative=alternative,
        )
    elif metric_type == "binary":
        result = two_proportion_test(
            control[metric].to_numpy(),
            treatment[metric].to_numpy(),
            alternative=alternative,
            alpha=alpha,
        )
    else:
        result = welch_ttest(
            control[metric].to_numpy(),
            treatment[metric].to_numpy(),
            alternative=alternative,
            alpha=alpha,
            exact_if_skewed=True,
        )
    return result, control, treatment


def compare_arms(
    units: pd.DataFrame,
    *,
    metric: str,
    metric_type: str,
    unit_col: str,
    control_label: str,
    treatment_labels: list[str],
    alpha: float,
    alternative: str = "two-sided",
) -> dict[str, Any]:
    """Confirmatory treatment-vs-control tests for every arm.

    With K > 1 arms the family-wise error rate is controlled at ``alpha``:
    p-values are Holm-adjusted, and each interval has level ``1 - alpha/K``
    (Bonferroni), so all K intervals cover jointly with probability at least
    ``1 - alpha``. With one arm this is the ordinary test at ``alpha``.
    """
    k = len(treatment_labels)
    tests: dict[str, tuple[TestResult, pd.DataFrame, pd.DataFrame]] = {}
    for arm in treatment_labels:
        tests[arm] = _primary_test(
            units,
            metric=metric,
            metric_type=metric_type,
            unit_col=unit_col,
            control_label=control_label,
            treatment_label=arm,
            alpha=alpha / k,
            alternative=alternative,
        )
    family = None
    if k > 1:
        p_values = [1.0 if t[0].p_value is None else float(t[0].p_value) for t in tests.values()]
        family = holm(p_values, alpha=alpha, labels=list(treatment_labels))
        family["interval_correction"] = "bonferroni"
        family["interval_level"] = 1 - alpha / k
    return {"tests": tests, "family": family}


def _bayesian_summary(
    control: pd.DataFrame,
    treatment: pd.DataFrame,
    *,
    metric: str,
    metric_type: str,
    practical_effect: float,
    seed: int,
    higher_is_better: bool,
) -> dict[str, Any]:
    if metric_type != "binary":
        return revenue_model(
            control[metric].to_numpy(),
            treatment[metric].to_numpy(),
            seed=seed,
            higher_is_better=higher_is_better,
        )
    c_vals = control[metric].dropna()
    t_vals = treatment[metric].dropna()
    return beta_binomial_ab(
        conversions_control=int(c_vals.sum()),
        n_control=int(len(c_vals)),
        conversions_treatment=int(t_vals.sum()),
        n_treatment=int(len(t_vals)),
        practical_effect=practical_effect,
        seed=seed,
        higher_is_better=higher_is_better,
    )


def _design_propensity(experiment: dict[str, Any], control_label: str, arm: str) -> float | None:
    """Planned probability of the treatment arm among the two compared arms."""
    allocation = experiment.get("expected_allocation") or {}
    shares = [float(allocation.get(label) or 0.0) for label in (control_label, arm)]
    return shares[1] / sum(shares) if min(shares) > 0 else None


def _arm_analysis(
    units: pd.DataFrame,
    experiment: dict[str, Any],
    *,
    arm: str,
    freq: TestResult,
    control: pd.DataFrame,
    treatment: pd.DataFrame,
    metric: str,
    metric_type: str,
    clustered: bool,
    control_label: str,
    alpha: float,
    higher_is_better: bool,
    seed: int,
    detailed: bool,
    guardrail_alpha: float,
    cluster_col: str | None,
) -> dict[str, Any]:
    """Secondary analyses for one treatment arm against control.

    ``detailed`` adds segments and causal estimates, which are exploratory and
    computed only for the arm shown in detail.
    """
    warnings: list[str] = []
    bayes: dict[str, Any] | None = None
    if clustered or metric_type == "ratio":
        warnings.append("Bayesian summary is not computed for clustered or ratio metrics.")
        if experiment.get("max_expected_loss") is not None:
            warnings.append(
                "The plan limits the expected loss, which cannot be computed for this metric, "
                "so the plan can never reach SHIP."
            )
    else:
        try:
            bayes = _bayesian_summary(
                control,
                treatment,
                metric=metric,
                metric_type=metric_type,
                practical_effect=float(experiment.get("minimum_practical_effect") or 0.0),
                seed=seed,
                higher_is_better=higher_is_better,
            )
        except (ExperimentIQError, ArithmeticError, ValueError) as exc:
            bayes = {"error": f"{type(exc).__name__}: {exc}"}
            warnings.append(f"The Bayesian summary failed: {exc}")

    cuped = None
    covariate = str(experiment.get("cuped_covariate") or DEFAULT_COVARIATE)
    if experiment.get("cuped_covariate") and covariate not in units.columns:
        warnings.append(f"CUPED was skipped: covariate '{covariate}' is not in the dataset.")
    if not clustered and metric_type != "ratio" and covariate in units.columns:
        try:
            cuped = cuped_adjust(
                units,
                outcome=metric,
                covariate=covariate,
                control_label=control_label,
                treatment_label=arm,
            )
        except ExperimentIQError as exc:
            cuped = {"error": str(exc)}
        if cuped and cuped.get("warning"):
            warnings.append(str(cuped["warning"]))

    segments: dict[str, Any] = {}
    causal = None
    if detailed and not clustered and metric_type != "ratio":
        for col in ["device_type", "country", "customer_segment"]:
            if col in units.columns:
                segments[col] = segment_effects(
                    units,
                    segment_col=col,
                    metric_col=metric,
                    control_label=control_label,
                    treatment_label=arm,
                    metric_type="binary" if metric_type == "binary" else "continuous",
                    prespecified=experiment.get("prespecified_segments"),
                    alpha=alpha,
                )
        features = [
            c for c in ["pre_experiment_revenue", "pre_experiment_sessions"] if c in units.columns
        ]
        if features and len(units) >= 80:
            work = units.loc[units["variant"].isin([control_label, arm])].copy()
            work["_w"] = (work["variant"] == arm).astype(int)
            propensity = _design_propensity(experiment, control_label, arm)
            try:
                cate = estimate_cate(
                    work,
                    outcome=metric,
                    treatment_col="_w",
                    features=features,
                    method="t_learner",
                    seed=seed,
                    propensity=propensity,
                )
                y = np.asarray(cate["y_test"], dtype=float)
                w = np.asarray(cate["w_test"], dtype=int)
                tau = np.asarray(cate["cate"], dtype=float)
                # Rank by improvement, which is a reduction for lower-is-better metrics.
                gain = tau if higher_is_better else -tau
                curve = uplift_curve(y, w, gain)
                causal = {
                    "cate": {
                        k: v
                        for k, v in cate.items()
                        if k not in {"cate", "y_test", "w_test", "test_index"}
                    },
                    "uplift_curve": curve,
                    "qini_curve": qini_curve(y, w, gain),
                    "auuc": auuc(curve),
                    "policy_value": policy_value(y, w, gain, propensity=propensity),
                    "calibration": calibration_table(y, w, tau),
                    "doubly_robust": estimate_doubly_robust(
                        work,
                        outcome=metric,
                        treatment_col="_w",
                        features=features,
                        seed=seed,
                        propensity=propensity,
                    ),
                    "claim_type": "exploratory",
                }
            except (ExperimentIQError, ValueError) as exc:
                causal = {"error": str(exc)}

    guardrails = evaluate_guardrails(
        units,
        list(experiment.get("guardrails") or []),
        control_label=control_label,
        treatment_label=arm,
        alpha=guardrail_alpha,
        cluster_col=cluster_col,
    )
    for row in guardrails:
        gaps = row.get("n_missing_control", 0) + row.get("n_missing_treatment", 0)
        if gaps:
            warnings.append(
                f"Guardrail '{row['metric']}' is missing for {gaps} users, who were left out of it."
            )

    # Business projections need traffic (and, for money, a value per unit) from
    # the analyst. Nothing is assumed. Projections use the oriented improvement,
    # so for a lower-is-better metric they count units avoided.
    impact = None
    monthly_users = _optional_float(experiment.get("monthly_users"))
    if monthly_users is not None:
        sign = 1.0 if higher_is_better else -1.0
        ci = freq.ci
        low, high = (freq.estimate, freq.estimate) if ci is None else (ci.low, ci.high)
        oriented_low, oriented_high = sorted([sign * float(low), sign * float(high)])
        impact = estimate_impact(
            absolute_lift=sign * float(freq.estimate),
            ci_low=oriented_low,
            ci_high=oriented_high,
            monthly_users=monthly_users,
            revenue_per_conversion=_optional_float(experiment.get("revenue_per_conversion")),
            gross_margin=float(experiment.get("gross_margin", 1.0)),
            implementation_cost=float(experiment.get("implementation_cost", 0.0)),
            metric_type="ratio" if clustered else metric_type,
            value_per_unit=_optional_float(experiment.get("value_per_unit")),
        )
        impact["higher_is_better"] = higher_is_better
        if not higher_is_better:
            impact["uncertainty_note"] = (
                f"{impact.get('uncertainty_note', '')} The metric is lower-is-better: "
                "incremental units are units avoided, and monetary figures are savings."
            ).strip()

    return {
        "bayesian": bayes,
        "cuped": cuped,
        "segments": segments,
        "causal": causal,
        "guardrails": guardrails,
        "impact": impact,
        "warnings": warnings,
    }


DECISION_PRIORITY = [
    DecisionLabel.INVALID_EXPERIMENT,
    DecisionLabel.STOP_FOR_HARM,
    DecisionLabel.CONTINUE_EXPERIMENT,
    DecisionLabel.INCONCLUSIVE,
    DecisionLabel.DO_NOT_SHIP,
]


def combine_arm_decisions(
    decisions: dict[str, Decision], improvements: dict[str, float]
) -> tuple[dict[str, Any], str]:
    """Overall recommendation for an A/B/n test and the arm it refers to.

    Every arm's decision already uses the family-wise (Holm) significance.
    If any arm meets the full SHIP rule, the arm with the largest improvement
    among those is recommended. Otherwise harm in any arm takes precedence,
    then an incomplete sample, then INCONCLUSIVE; DO_NOT_SHIP is returned only
    when every arm is DO_NOT_SHIP.
    """
    shippable = [arm for arm, d in decisions.items() if d.label == DecisionLabel.SHIP]
    if shippable:
        arm = max(shippable, key=lambda a: improvements[a])
        chosen = decisions[arm]
        others = [a for a in shippable if a != arm]
        explanation = f"Ship '{arm}'. {chosen.explanation}"
        if others:
            explanation += (
                f" Arms {others} also met the rule; '{arm}' has the largest estimated improvement."
            )
        return _overall(chosen, arm, explanation, decisions), arm

    labels = {d.label for d in decisions.values()}
    if labels == {DecisionLabel.DO_NOT_SHIP}:
        label = DecisionLabel.DO_NOT_SHIP
    else:
        label = next(
            lbl for lbl in DECISION_PRIORITY if lbl in labels and lbl != DecisionLabel.DO_NOT_SHIP
        )
    candidates = [a for a, d in decisions.items() if d.label == label]
    arm = max(candidates, key=lambda a: improvements[a])
    chosen = decisions[arm]
    explanation = f"No arm meets the SHIP rule. '{arm}': {chosen.explanation}"
    return _overall(chosen, arm, explanation, decisions), arm


def _overall(
    chosen: Decision, arm: str, explanation: str, decisions: dict[str, Decision]
) -> dict[str, Any]:
    payload = chosen.to_dict()
    payload["explanation"] = explanation
    payload["arm"] = arm
    payload["per_arm"] = {
        a: {"label": d.label.value, "reason_codes": d.reason_codes} for a, d in decisions.items()
    }
    return payload


def analyze_experiment(
    frame: pd.DataFrame,
    *,
    experiment: dict[str, Any],
    expected_allocation: dict[str, float] | None = None,
    seed: int = 42,
    prior_looks: list[dict[str, Any]] | None = None,
    results_seen: bool = False,
) -> dict[str, Any]:
    """Quality checks, inference, and the decision for one dataset.

    ``prior_looks`` holds the cumulative counts of earlier looks (the
    ``current_look`` of earlier results) and is used only with the
    ``obrien_fleming`` stopping rule. ``results_seen`` says that a smaller part of the
    data was analysed before; a fixed-horizon sample may then not outgrow its plan.
    """
    control_label = str(experiment.get("control_label", "control"))
    metric = str(experiment.get("primary_metric", "converted"))
    metric_type = str(experiment.get("metric_type", "binary"))
    if metric_type not in SUPPORTED_METRIC_TYPES:
        raise ValidationError(f"metric_type must be one of {sorted(SUPPORTED_METRIC_TYPES)}")
    unit_col = str(experiment.get("randomization_unit", "user_id"))
    alpha = float(experiment.get("alpha", 0.05))
    higher_is_better = as_bool(experiment.get("higher_is_better"), default=True)
    alternative = str(experiment.get("alternative") or "two-sided")
    check_direction(alternative, higher_is_better)
    expected_allocation = expected_allocation or experiment.get("expected_allocation")
    experiment = {**experiment, "expected_allocation": expected_allocation}
    arms = treatment_arms(experiment, control_label, expected_allocation)
    stopping_rule = str(experiment.get("stopping_rule") or "fixed_horizon")
    check_plan(experiment, n_arms=len(arms))

    if metric_type != "ratio" and metric not in frame.columns:
        raise ValidationError(f"primary metric column '{metric}' is not in the dataset")
    if unit_col != "user_id" and unit_col not in frame.columns:
        raise ValidationError(f"randomization unit column '{unit_col}' is not in the dataset")

    frame = normalize_types(frame, numeric=() if metric_type == "ratio" else (metric,))
    _require_numeric(frame, metric=metric, metric_type=metric_type)
    if metric_type == "ratio":
        for col in RATIO_COLUMNS:
            if col not in frame.columns:
                raise ValidationError(f"ratio metrics require a '{col}' column")

    quality = check_quality(frame, experiment, expected_allocation)

    extra = _unit_aggregations(
        frame, experiment, metric=metric, metric_type=metric_type, unit_col=unit_col
    )
    units = unit_metrics(frame, extra_aggregations=extra)
    variants_present = sorted(units["variant"].dropna().astype(str).unique())
    ignored_variants = [v for v in variants_present if v not in {control_label, *arms}]
    warnings: list[str] = []
    if ignored_variants:
        warnings.append(
            f"Variants {ignored_variants} are not analysed: they are neither control "
            f"('{control_label}') nor a planned treatment arm {arms}."
        )

    counts = units["variant"].astype(str).value_counts()
    too_small = [label for label in [control_label, *arms] if int(counts.get(label, 0)) < 2]
    if too_small:
        if not quality["blocks_decision"]:
            raise InsufficientDataError(
                f"Arms {too_small} need at least two units each; found variants {variants_present}."
            )
        return _invalid_result(experiment, quality, units, warnings, seed)
    if "infinite_values" in quality["blocking_checks"]:
        return _invalid_result(experiment, quality, units, warnings, seed)

    clustered = unit_col != "user_id"
    try:
        comparison = compare_arms(
            units,
            metric=metric,
            metric_type=metric_type,
            unit_col=unit_col,
            control_label=control_label,
            treatment_labels=arms,
            alpha=alpha,
            alternative=alternative,
        )
    except ExperimentIQError:
        if quality["blocks_decision"]:
            return _invalid_result(experiment, quality, units, warnings, seed)
        raise
    tests = comparison["tests"]
    family = comparison["family"]
    first = tests[arms[0]][0]
    n_analysis_units = int(first.n_control + sum(t[0].n_treatment for t in tests.values()))
    sign = 1.0 if higher_is_better else -1.0
    improvements = {arm: sign * float(tests[arm][0].estimate) for arm in arms}

    policy = DecisionPolicy(
        alpha=alpha,
        minimum_practical_effect=_optional_float(experiment.get("minimum_practical_effect")),
        max_expected_loss=_optional_float(experiment.get("max_expected_loss")),
    )
    planned = experiment.get("planned_sample_size")
    sequential = None
    if stopping_rule == "obrien_fleming" and not quality["blocks_decision"]:
        sequential = _sequential_look(
            first,
            prior_looks or [],
            planned=int(planned) if planned else None,
            alpha=alpha,
            higher_is_better=higher_is_better,
            schedule=parse_schedule(experiment.get("information_fractions")),
            data_version=experiment.get("data_version"),
        )
    design_problems = []
    if (
        stopping_rule == "fixed_horizon"
        and results_seen
        and planned
        and n_analysis_units > (1 + MAX_OVERRUN) * int(planned)
    ):
        design_problems.append("SAMPLE_GREW_AFTER_INTERIM_RESULTS")
    family_by_arm = {} if family is None else {r["label"]: r for r in family["results"]}

    def _run_arm(arm: str, detailed: bool) -> tuple[dict[str, Any], Decision]:
        freq, control, treatment = tests[arm]
        secondary = _arm_analysis(
            units,
            experiment,
            arm=arm,
            freq=freq,
            control=control,
            treatment=treatment,
            metric=metric,
            metric_type=metric_type,
            clustered=clustered,
            control_label=control_label,
            alpha=alpha,
            higher_is_better=higher_is_better,
            seed=seed,
            detailed=detailed,
            guardrail_alpha=alpha if sequential is None else sequential["guardrail_alpha"],
            cluster_col=unit_col if clustered else None,
        )
        bayes = secondary["bayesian"]
        multiple = None
        if arm in family_by_arm:
            multiple = {"method": "holm", "primary_rejected": family_by_arm[arm]["reject"]}
        decision = decide(
            quality=quality,
            frequentist=freq.to_dict(),
            bayesian=None if bayes is None else bayes.get("overall", bayes),
            bayesian_supported=not (clustered or metric_type == "ratio"),
            guardrails=secondary["guardrails"],
            planned_guardrails=list(experiment.get("guardrails") or []),
            planned_sample_size=int(planned) if planned else None,
            observed_sample_size=n_analysis_units,
            policy=policy,
            sequential=sequential,
            economic=secondary["impact"],
            multiple_testing=multiple,
            preregistered=bool(experiment.get("preregistered", False)),
            higher_is_better=higher_is_better,
            design_problems=design_problems,
        )
        return secondary, decision

    if len(arms) == 1:
        focus = arms[0]
        secondary, single = _run_arm(focus, detailed=True)
        decision_payload = single.to_dict()
        arm_rows: list[dict[str, Any]] = []
    else:
        quick = {arm: _run_arm(arm, detailed=False) for arm in arms}
        decision_payload, focus = combine_arm_decisions(
            {a: quick[a][1] for a in arms}, improvements
        )
        secondary, _ = _run_arm(focus, detailed=True)
        arm_rows = [
            _arm_row(
                arm,
                tests[arm][0],
                family_by_arm[arm],
                quick[arm][1],
                quick[arm][0],
                improvements[arm],
            )
            for arm in arms
        ]

    freq, _, _ = tests[focus]
    warnings.extend(secondary["warnings"])
    if secondary["impact"] is None:
        warnings.append(
            "No business projection: set monthly_users (and revenue_per_conversion or "
            "value_per_unit for monetary figures) in the experiment config."
        )
    methodology: dict[str, Any] = {
        "unit": unit_col,
        "primary_metric": metric,
        "metric_type": metric_type,
        "higher_is_better": higher_is_better,
        "primary_test": freq.method,
        "alpha": alpha,
        "alternative": alternative,
        "stopping_rule": stopping_rule,
        "control": control_label,
        "treatment_arms": arms,
        "note": "Event rows are aggregated to the randomization unit before inference.",
    }
    if family is not None:
        methodology["multiplicity"] = (
            f"{len(arms)} treatment-vs-control comparisons: Holm-adjusted p-values (FWER {alpha}), "
            f"Bonferroni-simultaneous {family['interval_level']:.1%} intervals."
        )
        methodology["detailed_arm"] = focus
    analysis = {
        "methodology": methodology,
        "frequentist": freq.to_dict(),
        "bayesian": secondary["bayesian"],
        "cuped": secondary["cuped"],
        "segments": secondary["segments"],
        "causal": secondary["causal"],
        "guardrails": secondary["guardrails"],
        "warnings": warnings,
        "ignored_variants": ignored_variants,
        "descriptives": _descriptives(units, metric, control_label, focus, n_analysis_units, freq),
        "arms": arm_rows,
        "multiple_testing": family,
        "sequential": sequential,
    }
    impact = secondary["impact"]
    report = build_report(
        experiment=experiment,
        quality=quality,
        analysis=analysis,
        decision=decision_payload,
        impact=impact,
        seed=seed,
        data_version=str(experiment.get("data_version", "uploaded")),
    )
    return {
        "quality": quality,
        "analysis": analysis,
        "impact": impact,
        "decision": decision_payload,
        "report": report,
        "n_units": n_analysis_units,
    }


def _arm_row(
    arm: str,
    freq: TestResult,
    family_row: dict[str, Any],
    decision: Decision,
    secondary: dict[str, Any],
    improvement: float,
) -> dict[str, Any]:
    bayes = secondary["bayesian"]
    overall = None if bayes is None else bayes.get("overall", bayes)
    return {
        "arm": arm,
        "estimate": float(freq.estimate),
        "improvement": improvement,
        "ci": None if freq.ci is None else freq.ci.to_dict(),
        "p_value": freq.p_value,
        "p_value_holm": family_row["p_adjusted"],
        "rejected_holm": family_row["reject"],
        "n_treatment": int(freq.n_treatment),
        "probability_of_superiority": None
        if overall is None
        else overall.get("probability_of_superiority"),
        "guardrails_ok": all(
            guardrail_problem(g) is None and not g.get("harm") for g in secondary["guardrails"]
        ),
        "decision": decision.label.value,
        "reason_codes": decision.reason_codes,
    }


def _descriptives(
    units: pd.DataFrame,
    metric: str,
    control_label: str,
    treatment_label: str,
    n_units: int,
    freq: TestResult,
) -> dict[str, Any]:
    control = units.loc[units["variant"] == control_label]
    treatment = units.loc[units["variant"] == treatment_label]

    def _mean(group: pd.DataFrame, col: str) -> float | None:
        if col not in group.columns or group[col].dropna().empty:
            return None
        return float(group[col].mean())

    return {
        "n_control": int(freq.n_control),
        "n_treatment": int(freq.n_treatment),
        "n_units": n_units,
        "metric_control": _mean(control, metric),
        "metric_treatment": _mean(treatment, metric),
        "conversion_control": _mean(control, "converted"),
        "conversion_treatment": _mean(treatment, "converted"),
        "revenue_control": _mean(control, "revenue"),
        "revenue_treatment": _mean(treatment, "revenue"),
    }


def _invalid_result(
    experiment: dict[str, Any],
    quality: dict[str, Any],
    units: pd.DataFrame,
    warnings: list[str],
    seed: int,
) -> dict[str, Any]:
    """Result when data-quality failures leave nothing valid to analyse."""
    decision = decide(
        quality=quality,
        frequentist={},
        bayesian=None,
        guardrails=[],
        planned_sample_size=None,
        observed_sample_size=int(len(units)),
    ).to_dict()
    analysis: dict[str, Any] = {
        "methodology": {"unit": experiment.get("randomization_unit", "user_id")},
        "frequentist": None,
        "bayesian": None,
        "cuped": None,
        "segments": {},
        "causal": None,
        "guardrails": [],
        "warnings": [*warnings, "Inference was skipped because the data failed validity checks."],
        "ignored_variants": [],
        "descriptives": None,
        "arms": [],
        "multiple_testing": None,
        "sequential": None,
    }
    report = build_report(
        experiment=experiment,
        quality=quality,
        analysis=analysis,
        decision=decision,
        impact=None,
        seed=seed,
        data_version=str(experiment.get("data_version", "uploaded")),
    )
    return {
        "quality": quality,
        "analysis": analysis,
        "impact": None,
        "decision": decision,
        "report": report,
        "n_units": int(len(units)),
    }
