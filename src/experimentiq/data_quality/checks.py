"""Data-quality checks for randomized experiment tables."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import chi2_contingency, ks_2samp

from experimentiq.data_quality.schema import non_numeric_example, normalize_types
from experimentiq.randomization.srm import sample_ratio_mismatch
from experimentiq.types import QualityFinding, Severity

# How each known column is collapsed to one value per unit.
UNIT_AGGREGATIONS: dict[str, str] = {
    "variant": "first",
    "experiment_id": "first",
    "assignment_timestamp": "min",
    "event_timestamp": "max",
    "converted": "max",
    "revenue": "sum",
    "session_count": "sum",
    "device_type": "first",
    "country": "first",
    "customer_segment": "first",
    "ratio_numerator": "sum",
    "ratio_denominator": "sum",
    "pre_experiment_revenue": "first",
    "pre_experiment_sessions": "first",
    "pre_experiment_conversions": "first",
    "cluster_id": "first",
}


def _finding(
    check: str,
    severity: Severity,
    message: str,
    details: dict[str, Any] | None = None,
    blocks: bool = False,
) -> QualityFinding:
    return QualityFinding(
        check=check,
        severity=severity,
        message=message,
        details=details or {},
        blocks_decision=blocks,
    )


def aggregate_to_unit(
    frame: pd.DataFrame,
    unit_col: str = "user_id",
    extra_aggregations: dict[str, str] | None = None,
) -> pd.DataFrame:
    """Collapse event rows to the randomization unit before inference.

    Outcomes are summed (or maxed for binary conversion) per unit and
    pre-treatment attributes keep their first value. ``extra_aggregations``
    lets callers keep additional columns, for example a custom primary metric.
    A summed column stays missing when every value of the unit is missing; it
    does not become zero.
    """
    aggregations: dict[str, Any] = {**UNIT_AGGREGATIONS, **(extra_aggregations or {})}
    present = {k: v for k, v in aggregations.items() if k in frame.columns and k != unit_col}
    grouped = frame.groupby(unit_col, as_index=False)
    units = grouped.agg(present)
    for column, how in present.items():
        if how == "sum" and frame[column].isna().any():
            units[column] = grouped[column].sum(min_count=1)[column]
    return units


def _variant_and_srm_findings(
    counts: Mapping[Any, int],
    expected_allocation: dict[str, float] | None,
    srm_alpha: float,
) -> list[QualityFinding]:
    """Check observed variant labels against the plan, then run SRM.

    Planned variants that received no units are kept with a count of zero so
    that an empty arm is detected as a sample ratio mismatch instead of being
    silently dropped.
    """
    findings: list[QualityFinding] = []
    observed = {str(k): int(v) for k, v in counts.items()}
    if expected_allocation:
        expected = {str(k): float(v) for k, v in expected_allocation.items()}
        unexpected = sorted(set(observed) - set(expected))
        if unexpected:
            findings.append(
                _finding(
                    "unexpected_variants",
                    Severity.CRITICAL,
                    (
                        f"Variants {unexpected} are not in the planned allocation "
                        f"{sorted(expected)}. Check labels (case, spelling) and the mapping."
                    ),
                    {"unexpected": unexpected, "planned": sorted(expected)},
                    blocks=True,
                )
            )
            return findings
        observed = {label: observed.get(label, 0) for label in expected}
    else:
        expected = {label: 1.0 / len(observed) for label in observed} if observed else {}

    if sum(1 for n in observed.values() if n > 0) < 2 and not expected_allocation:
        findings.append(
            _finding(
                "insufficient_variants",
                Severity.CRITICAL,
                f"At least two variants with assigned units are required; found {sorted(observed)}.",
                {"observed_counts": observed},
                blocks=True,
            )
        )
        return findings
    if len(observed) < 2:
        findings.append(
            _finding(
                "insufficient_variants",
                Severity.CRITICAL,
                "The planned allocation must contain at least two variants.",
                {"planned": sorted(expected)},
                blocks=True,
            )
        )
        return findings

    srm = sample_ratio_mismatch(observed, expected, alpha=srm_alpha)
    empty = [label for label, n in observed.items() if n == 0]
    message = srm["interpretation"]
    if empty:
        message = f"Planned variants {empty} received no units. " + message
    findings.append(
        _finding(
            "sample_ratio_mismatch",
            Severity.CRITICAL if srm["srm_detected"] or empty else Severity.INFO,
            message,
            srm,
            blocks=bool(srm["srm_detected"] or empty),
        )
    )
    return findings


RATIO_COLUMNS = ("ratio_numerator", "ratio_denominator")
MAX_MISSING_ASSIGNED = 0.01


def _metric_value_findings(
    frame: pd.DataFrame, metrics: tuple[str, ...], *, ratio: bool
) -> list[QualityFinding]:
    """Values that no estimate can use: infinities and impossible ratio parts."""
    findings: list[QualityFinding] = []
    numeric = [c for c in metrics if c in frame.columns and pd.api.types.is_numeric_dtype(frame[c])]
    infinite = {c: int(np.isinf(frame[c].astype(float)).sum()) for c in numeric}
    infinite = {c: n for c, n in infinite.items() if n}
    if infinite:
        findings.append(
            _finding(
                "infinite_values",
                Severity.CRITICAL,
                f"Infinite values in {sorted(infinite)}.",
                {"n_infinite": infinite},
                blocks=True,
            )
        )
    if ratio and set(RATIO_COLUMNS) <= set(numeric):
        complete = frame.dropna(subset=list(RATIO_COLUMNS))
        users = complete.groupby("user_id")[list(RATIO_COLUMNS)].sum()
        n_negative = int((frame["ratio_denominator"] < 0).sum())
        orphans = (users["ratio_denominator"] == 0) & (users["ratio_numerator"] != 0)
        if n_negative or orphans.any():
            findings.append(
                _finding(
                    "invalid_metrics",
                    Severity.CRITICAL,
                    (
                        f"{n_negative} negative denominators and {int(orphans.sum())} users with "
                        "a numerator but no denominator."
                    ),
                    {"n_negative": n_negative, "n_without_denominator": int(orphans.sum())},
                    blocks=True,
                )
            )
    return findings


def _repeated_event_findings(frame: pd.DataFrame, additive: bool) -> list[QualityFinding]:
    """Events that were logged twice are counted twice by summed metrics."""
    if "event_id" in frame.columns and frame["event_id"].notna().any():
        known = frame.loc[frame["event_id"].notna(), "event_id"]
        repeated, basis = int(known.duplicated().sum()), "event_id"
        message = f"{repeated} rows repeat an earlier event_id."
    else:
        repeated, basis = int(frame.duplicated().sum()), "identical rows"
        message = f"{repeated} fully duplicated rows."
    if not repeated:
        return []
    if not additive:
        return [
            _finding("duplicate_records", Severity.WARNING, message, {"duplicate_rows": repeated})
        ]
    return [
        _finding(
            "duplicate_events",
            Severity.CRITICAL,
            (
                f"{message} The metric is added up per user, so repeated events count twice. "
                "Remove them, or add an event_id column if they are separate events."
            ),
            {"duplicate_rows": repeated, "basis": basis},
            blocks=True,
        )
    ]


def _missing_unit_findings(
    observed: Mapping[Any, int], assigned: Mapping[str, int]
) -> list[QualityFinding]:
    """Compare the units in the data with the assignment log (intention to treat)."""
    log = {str(k): int(v) for k, v in assigned.items()}
    present = {arm: int(observed.get(arm, 0)) for arm in log}
    lost = {arm: log[arm] - present[arm] for arm in log}
    if not any(lost.values()):
        return []
    details = {"assigned": log, "in_data": present, "missing": lost}
    if min(lost.values()) < 0:
        return [
            _finding(
                "missing_assigned_units",
                Severity.CRITICAL,
                "The data contain more units than were assigned.",
                details,
                blocks=True,
            )
        ]
    table = [[lost[arm], present[arm]] for arm in log if log[arm] > 0]
    uneven = len(table) > 1 and chi2_contingency(table)[1] < 0.01
    worst = max(lost[arm] / log[arm] for arm in log if log[arm] > 0)
    blocks = bool(uneven or worst > MAX_MISSING_ASSIGNED)
    return [
        _finding(
            "missing_assigned_units",
            Severity.CRITICAL if blocks else Severity.WARNING,
            (
                f"{sum(lost.values())} assigned units are not in the data (at most {worst:.1%} of "
                "an arm). Include every assigned unit, with 0 for those without activity."
            ),
            details,
            blocks=blocks,
        )
    ]


def _window_findings(frame: pd.DataFrame, days: float) -> list[QualityFinding]:
    """Users who entered too late to be observed for the whole planned window."""
    if not {"assignment_timestamp", "event_timestamp"} <= set(frame.columns):
        return [
            _finding(
                "observation_window_not_verified",
                Severity.WARNING,
                "The plan sets an observation window, but the data have no timestamps to check it.",
            )
        ]
    end = frame[["assignment_timestamp", "event_timestamp"]].max().max()
    entered = frame.groupby("user_id")["assignment_timestamp"].min()
    late = int((entered + pd.Timedelta(days=days) > end).sum())
    if not late:
        return []
    return [
        _finding(
            "incomplete_observation_windows",
            Severity.CRITICAL,
            (
                f"{late} users were observed for less than {days:g} days. Wait for their window "
                "to end, or analyse only the users assigned early enough."
            ),
            {"n_users": late, "window_days": days, "data_end": str(end)},
            blocks=True,
        )
    ]


def run_quality_checks(
    frame: pd.DataFrame,
    expected_allocation: dict[str, float] | None = None,
    randomization_unit: str = "user_id",
    observation_unit: str = "user_id",
    srm_alpha: float = 0.001,
    primary_metric: str | None = "converted",
    binary_metrics: tuple[str, ...] = ("converted",),
    ratio: bool = False,
    additive: bool = False,
    assigned_counts: Mapping[str, int] | None = None,
    observation_window_days: float | None = None,
) -> dict[str, Any]:
    """Run validity checks on an experiment table.

    Only ``user_id`` and ``variant`` are required. Checks that depend on
    optional columns (timestamps, covariates, revenue) are skipped when the
    column is absent. Missing values in ``primary_metric`` block the decision
    because outcome attrition can bias the comparison.

    Sample ratios are tested on ``randomization_unit``. Users in the same
    cluster are assigned together, so a chi-square test on user counts would
    reject valid cluster-randomized experiments.

    ``ratio`` means that the primary metric is ``ratio_numerator`` over
    ``ratio_denominator``. ``additive`` means that a metric in the plan is summed or
    averaged over event rows, so that repeated events would change it.
    ``assigned_counts`` are the units per arm in the assignment log, and
    ``observation_window_days`` the planned follow-up of each user.
    """
    findings: list[QualityFinding] = []
    missing_required = [c for c in ("user_id", "variant") if c not in frame.columns]
    if missing_required:
        findings.append(
            _finding(
                "missing_required_columns",
                Severity.CRITICAL,
                f"Required columns are missing: {missing_required}.",
                {"missing": missing_required},
                blocks=True,
            )
        )
        return _pack(findings, frame, randomization_unit, observation_unit)
    n_rows = len(frame)
    if n_rows == 0:
        findings.append(
            _finding("empty_dataset", Severity.CRITICAL, "Dataset is empty.", blocks=True)
        )
        return _pack(findings, frame, randomization_unit, observation_unit)

    frame = normalize_types(frame, numeric=(primary_metric,) if primary_metric else ())
    if randomization_unit != observation_unit:
        findings.append(
            _finding(
                "unit_mismatch",
                Severity.WARNING,
                (
                    f"Randomization unit is '{randomization_unit}' but observation unit is "
                    f"'{observation_unit}'. Inference must be aggregated to the randomization unit."
                ),
                {"randomization_unit": randomization_unit, "observation_unit": observation_unit},
            )
        )

    outcomes = RATIO_COLUMNS if ratio else tuple(m for m in (primary_metric,) if m)
    missing = frame.isna().mean().sort_values(ascending=False)
    missing_cols = {col: float(rate) for col, rate in missing.items() if rate > 0}
    if missing_cols:
        critical_missing = any(
            col in missing_cols and missing_cols[col] > 0
            for col in ["user_id", "variant", *outcomes]
        )
        findings.append(
            _finding(
                "missing_values",
                Severity.CRITICAL if critical_missing else Severity.WARNING,
                "Missing values detected.",
                {"missing_rate": missing_cols},
                blocks=critical_missing,
            )
        )

    findings.extend(_metric_value_findings(frame, outcomes, ratio=ratio))
    findings.extend(_repeated_event_findings(frame, additive))

    assignment_nunique = frame.groupby("user_id")["variant"].nunique()
    conflicted = assignment_nunique[assignment_nunique > 1]
    if len(conflicted):
        findings.append(
            _finding(
                "duplicate_user_assignments",
                Severity.CRITICAL,
                f"{len(conflicted)} users have conflicting variant assignments.",
                {"n_conflicted_users": int(len(conflicted))},
                blocks=True,
            )
        )

    srm_unit = randomization_unit if randomization_unit in frame.columns else "user_id"
    if srm_unit != "user_id":
        clusters_per_user = frame.groupby("user_id")[srm_unit].nunique()
        n_without = int((clusters_per_user == 0).sum())
        if n_without:
            findings.append(
                _finding(
                    "missing_randomization_unit",
                    Severity.CRITICAL,
                    f"{n_without} users have no {srm_unit}, so their cluster is unknown.",
                    {"randomization_unit": srm_unit, "n_users": n_without},
                    blocks=True,
                )
            )
        n_several = int((clusters_per_user > 1).sum())
        if n_several:
            findings.append(
                _finding(
                    "users_in_several_clusters",
                    Severity.CRITICAL,
                    (
                        f"{n_several} user ids appear in more than one {srm_unit}. "
                        "A user id must name one person across all clusters."
                    ),
                    {"randomization_unit": srm_unit, "n_users": n_several},
                    blocks=True,
                )
            )
        arms_per_cluster = frame.groupby(srm_unit)["variant"].nunique()
        n_split = int((arms_per_cluster > 1).sum())
        if n_split:
            findings.append(
                _finding(
                    "split_clusters",
                    Severity.CRITICAL,
                    f"{n_split} values of {srm_unit} contain more than one variant.",
                    {"randomization_unit": srm_unit, "n_split": n_split},
                    blocks=True,
                )
            )

    for col in ["assignment_timestamp", "event_timestamp"]:
        if col not in frame.columns:
            continue
        parsed = pd.to_datetime(frame[col], errors="coerce", utc=True)
        invalid = int((parsed.isna() & frame[col].notna()).sum())
        if invalid:
            findings.append(
                _finding(
                    "invalid_timestamps",
                    Severity.CRITICAL,
                    f"{invalid} invalid values in {col}.",
                    {"column": col, "invalid": invalid},
                    blocks=True,
                )
            )
        frame = frame.copy()
        frame[col] = parsed

    if {"assignment_timestamp", "event_timestamp"}.issubset(frame.columns):
        leakage = frame["event_timestamp"] < frame["assignment_timestamp"]
        n_leak = int(leakage.fillna(False).sum())
        if n_leak:
            findings.append(
                _finding(
                    "data_leakage",
                    Severity.CRITICAL,
                    f"{n_leak} events occur before assignment.",
                    {"n_pre_assignment_events": n_leak},
                    blocks=True,
                )
            )

    counts = (
        frame.dropna(subset=[srm_unit, "variant"])
        .drop_duplicates(srm_unit)["variant"]
        .astype(str)
        .value_counts()
        .to_dict()
    )
    findings.extend(_variant_and_srm_findings(counts, expected_allocation, srm_alpha))
    if assigned_counts:
        findings.extend(_missing_unit_findings(counts, assigned_counts))

    for binary_col in binary_metrics:
        if binary_col not in frame.columns:
            continue
        values = frame[binary_col].dropna()
        n_invalid = int((~values.isin([0, 1, 0.0, 1.0, True, False])).sum())
        if n_invalid:
            findings.append(
                _finding(
                    "invalid_metrics",
                    Severity.CRITICAL,
                    f"{n_invalid} values in {binary_col} are not binary.",
                    {"column": binary_col, "n_invalid": n_invalid},
                    blocks=True,
                )
            )

    if primary_metric in frame.columns and primary_metric not in binary_metrics:
        example = non_numeric_example(frame[primary_metric])
        if example is not None:
            findings.append(
                _finding(
                    "invalid_metrics",
                    Severity.CRITICAL,
                    f"{primary_metric} must be numeric; found text such as '{example}'.",
                    {"column": primary_metric, "example": example},
                    blocks=True,
                )
            )

    if "revenue" in frame.columns:
        revenue = pd.to_numeric(frame["revenue"], errors="coerce")
        if revenue.isna().any():
            findings.append(
                _finding(
                    "invalid_metrics",
                    Severity.WARNING,
                    "Non-numeric revenue values detected.",
                    {"n_invalid_revenue": int(revenue.isna().sum())},
                )
            )
        q1, q3 = revenue.quantile(0.25), revenue.quantile(0.75)
        iqr = q3 - q1
        if pd.notna(iqr) and iqr > 0:
            extreme = (revenue < q1 - 3 * iqr) | (revenue > q3 + 3 * iqr)
            n_ext = int(extreme.fillna(False).sum())
            if n_ext:
                findings.append(
                    _finding(
                        "extreme_values",
                        Severity.WARNING,
                        f"{n_ext} revenue values lie beyond 3 IQR.",
                        {"n_extreme": n_ext},
                    )
                )

    unit = aggregate_to_unit(frame.dropna(subset=["user_id", "variant"]))
    if unit["variant"].nunique() >= 2:
        for covariate in ["device_type", "country", "customer_segment"]:
            if covariate in unit.columns and unit[covariate].nunique() > 1:
                table = pd.crosstab(unit["variant"], unit[covariate])
                if table.shape[0] >= 2 and table.shape[1] >= 2:
                    _, p_value, _, _ = chi2_contingency(table)
                    if p_value < 0.01:
                        findings.append(
                            _finding(
                                "covariate_imbalance",
                                Severity.WARNING,
                                f"Pre-treatment imbalance detected for {covariate}.",
                                {"covariate": covariate, "p_value": float(p_value)},
                            )
                        )
        for covariate in ["pre_experiment_revenue", "pre_experiment_sessions"]:
            if covariate in unit.columns and pd.api.types.is_numeric_dtype(unit[covariate]):
                groups = [
                    unit.loc[unit["variant"] == v, covariate].dropna().to_numpy()
                    for v in unit["variant"].unique()
                ]
                if len(groups) >= 2 and all(len(g) > 5 for g in groups[:2]):
                    stat = ks_2samp(groups[0], groups[1])
                    if stat.pvalue < 0.01:
                        findings.append(
                            _finding(
                                "covariate_imbalance",
                                Severity.WARNING,
                                f"Pre-treatment imbalance detected for {covariate}.",
                                {"covariate": covariate, "p_value": float(stat.pvalue)},
                            )
                        )

        miss_by_arm = frame.groupby("variant").apply(
            lambda g: float(g.isna().mean().mean()), include_groups=False
        )
        if miss_by_arm.max() - miss_by_arm.min() > 0.02:
            findings.append(
                _finding(
                    "differential_missingness",
                    Severity.WARNING,
                    "Missingness differs across variants.",
                    {"missing_rate_by_variant": miss_by_arm.to_dict()},
                )
            )

    n_event_rows = n_rows
    n_users = int(frame["user_id"].nunique())
    if n_event_rows > n_users:
        findings.append(
            _finding(
                "repeated_observations",
                Severity.INFO,
                "Multiple rows per user detected. Analysis will aggregate to user_id.",
                {"n_rows": n_event_rows, "n_users": n_users},
            )
        )

    if observation_window_days:
        findings.extend(_window_findings(frame, float(observation_window_days)))
    elif "event_timestamp" in frame.columns and "assignment_timestamp" in frame.columns:
        window = (
            pd.to_datetime(frame["event_timestamp"], utc=True, errors="coerce")
            - pd.to_datetime(frame["assignment_timestamp"], utc=True, errors="coerce")
        ).dt.total_seconds() / 86400
        if window.notna().any() and float(window.max()) < 1:
            findings.append(
                _finding(
                    "incomplete_observation_windows",
                    Severity.WARNING,
                    "Observation window is shorter than one day for all rows.",
                    {"max_window_days": float(window.max())},
                )
            )

    return _pack(findings, frame, randomization_unit, observation_unit)


def _pack(
    findings: list[QualityFinding],
    frame: pd.DataFrame,
    randomization_unit: str,
    observation_unit: str,
) -> dict[str, Any]:
    blocking = [f for f in findings if f.blocks_decision]
    return {
        "n_rows": int(len(frame)),
        "n_users": int(frame["user_id"].nunique())
        if "user_id" in frame.columns and len(frame)
        else 0,
        "randomization_unit": randomization_unit,
        "observation_unit": observation_unit,
        "findings": [f.to_dict() for f in findings],
        "n_critical": sum(1 for f in findings if f.severity == Severity.CRITICAL),
        "n_warning": sum(1 for f in findings if f.severity == Severity.WARNING),
        "blocks_decision": bool(blocking),
        "blocking_checks": [f.check for f in blocking],
        "passed": not blocking,
    }
