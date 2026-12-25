"""Checks that model features and adjustment covariates precede treatment.

A column does not say when it was measured. What can be checked is checked: the outcome
and the assignment themselves, copies of them, columns that the schema defines as
outcomes, measurement times when the data have them, and differences between arms that
randomization would not produce. Everything else rests on the analyst's word, so results
carry ``timing: not verified`` unless measurement times were given.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from experimentiq.exceptions import ValidationError
from experimentiq.frequentist.continuous import welch_ttest

# Columns of the standard schema that are recorded after assignment.
OUTCOME_COLUMNS = frozenset(
    {
        "converted",
        "revenue",
        "session_count",
        "ratio_numerator",
        "ratio_denominator",
        "event_timestamp",
        "event_id",
    }
)
BALANCE_ALPHA = 0.001
COPY_CORRELATION = 1 - 1e-9


def _is_copy(values: pd.Series, outcome: pd.Series) -> bool:
    """Whether ``values`` is a linear function of the outcome."""
    known = values.notna() & outcome.notna()
    x, y = values[known].to_numpy(float), outcome[known].to_numpy(float)
    if x.size < 3 or np.ptp(x) == 0 or np.ptp(y) == 0:
        return False
    return bool(abs(np.corrcoef(x, y)[0, 1]) > COPY_CORRELATION)


def _identifies_arm(values: pd.Series, arm: pd.Series) -> bool:
    """Whether the column is constant within every arm but differs between arms."""
    levels = values.groupby(arm).nunique(dropna=False)
    return bool((levels <= 1).all() and values.nunique(dropna=False) > 1)


def _is_shifted(values: pd.Series, arm: pd.Series, alpha: float) -> bool:
    groups = [g.dropna().to_numpy(float) for _, g in values.groupby(arm)]
    if len(groups) != 2 or min(g.size for g in groups) < 2 or values.nunique() < 2:
        return False
    p_value = welch_ttest(groups[0], groups[1]).p_value
    return p_value is not None and p_value < alpha


def check_covariates(
    frame: pd.DataFrame,
    features: list[str],
    *,
    outcome: str,
    arm_col: str,
    measured_at: dict[str, str] | None = None,
    assigned_at: str | None = None,
) -> dict[str, Any]:
    """Reject features that cannot be pre-treatment and report what is unverified.

    ``measured_at`` names, for each feature, the column with its measurement time and
    ``assigned_at`` the column with the assignment time.
    """
    if not features:
        raise ValidationError("at least one pre-treatment feature is required")
    if len(set(features)) != len(features):
        raise ValidationError("a feature is listed more than once")
    missing = [c for c in [outcome, arm_col, *features] if c not in frame.columns]
    if missing:
        raise ValidationError(f"Missing columns: {missing}")
    unbalanced, copies = [], []
    for feature in features:
        if feature == outcome:
            raise ValidationError(f"'{feature}' is the outcome; features must be pre-treatment")
        if feature in {arm_col, "variant"}:
            raise ValidationError(f"'{feature}' is the treatment; features must be pre-treatment")
        if feature.startswith("post_"):
            raise ValidationError(f"'{feature}' is not usable: features must be pre-treatment")
        if feature in OUTCOME_COLUMNS:
            raise ValidationError(
                f"'{feature}' is measured after treatment; features must be pre-treatment"
            )
        values = frame[feature]
        if _identifies_arm(values, frame[arm_col]):
            raise ValidationError(f"'{feature}' repeats the treatment assignment")
        if not pd.api.types.is_numeric_dtype(values):
            continue
        if pd.api.types.is_numeric_dtype(frame[outcome]) and _is_copy(values, frame[outcome]):
            if not feature.startswith("pre_"):
                raise ValidationError(f"'{feature}' is a copy of the outcome")
            copies.append(feature)
        if _is_shifted(values, frame[arm_col], BALANCE_ALPHA / len(features)):
            unbalanced.append(feature)

    verified = _check_times(frame, features, measured_at or {}, assigned_at)
    warnings = [
        f"'{name}' differs between the arms more than randomization explains; it may have been "
        "measured after treatment."
        for name in unbalanced
    ]
    warnings += [f"'{name}' is an exact linear function of the outcome." for name in copies]
    return {
        "features": list(features),
        "timing": "verified" if verified else "not verified",
        "unbalanced": unbalanced,
        "warnings": warnings,
    }


def _check_times(
    frame: pd.DataFrame, features: list[str], measured_at: dict[str, str], assigned_at: str | None
) -> bool:
    """Compare measurement with assignment times. True when every feature was checked."""
    if not measured_at:
        return False
    if assigned_at is None:
        raise ValidationError("measured_at needs the assigned_at column")
    absent = [c for c in [assigned_at, *measured_at.values()] if c not in frame.columns]
    if absent:
        raise ValidationError(f"Missing columns: {absent}")
    assigned = pd.to_datetime(frame[assigned_at], utc=True, errors="coerce")
    complete = True
    for feature, column in measured_at.items():
        measured = pd.to_datetime(frame[column], utc=True, errors="coerce")
        if (measured > assigned).any():
            raise ValidationError(f"'{feature}' was measured after assignment")
        known = measured.notna() & assigned.notna()
        complete &= bool(known[frame[feature].notna()].all()) if feature in frame else True
    return complete and set(features) <= set(measured_at)


def check_propensity(propensity: float | None) -> None:
    if propensity is not None and not 0 < propensity < 1:
        raise ValidationError("the assignment probability must be between 0 and 1")
