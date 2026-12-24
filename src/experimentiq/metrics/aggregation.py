"""Aggregate experiment tables to the randomization unit."""

from __future__ import annotations

import pandas as pd

from experimentiq.data_quality.checks import aggregate_to_unit


def unit_metrics(
    frame: pd.DataFrame,
    unit_col: str = "user_id",
    extra_aggregations: dict[str, str] | None = None,
) -> pd.DataFrame:
    return aggregate_to_unit(frame, unit_col=unit_col, extra_aggregations=extra_aggregations)
