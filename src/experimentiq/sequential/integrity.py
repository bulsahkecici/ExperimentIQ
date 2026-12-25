"""Checks that a later dataset continues an earlier one from the same experiment."""

from __future__ import annotations

import pandas as pd

from experimentiq.data_quality.schema import normalize_types
from experimentiq.exceptions import ValidationError


def _per_user(frame: pd.DataFrame, outcome: str | None) -> pd.DataFrame:
    """Arm and (optionally) the yes/no outcome of each user, indexed by user id as text."""
    data = normalize_types(frame, numeric=(outcome,) if outcome else ())
    data = data.dropna(subset=["user_id", "variant"])
    if pd.api.types.is_float_dtype(data["user_id"]) and (data["user_id"] % 1 == 0).all():
        data = data.assign(user_id=data["user_id"].astype("int64"))
    columns = {"variant": "first"}
    if outcome and outcome in data.columns:
        columns[outcome] = "max"
    return data.astype({"user_id": str}).groupby("user_id").agg(columns)


def check_continuation(
    earlier: pd.DataFrame, current: pd.DataFrame, *, binary_outcome: str | None = None
) -> None:
    """Raise unless ``current`` holds every user of ``earlier`` in the same arm.

    A user may convert between two looks. A conversion that disappears means that the
    earlier data were changed, so it is rejected for ``binary_outcome``.
    """
    before, after = _per_user(earlier, binary_outcome), _per_user(current, binary_outcome)
    missing = ~before.index.isin(after.index)
    if missing.any():
        raise ValidationError(
            f"{int(missing.sum()):,} of the {len(before):,} users analysed earlier are missing "
            "from this dataset; upload the cumulative data"
        )
    after = after.loc[before.index]
    moved = int((before["variant"] != after["variant"]).sum())
    if moved:
        raise ValidationError(f"{moved:,} users changed arm since the earlier analysis")
    if binary_outcome in before.columns and binary_outcome in after.columns:
        lost = int(((before[binary_outcome] == 1) & (after[binary_outcome] != 1)).sum())
        if lost:
            raise ValidationError(
                f"{lost:,} conversions from the earlier analysis are gone from this dataset"
            )
