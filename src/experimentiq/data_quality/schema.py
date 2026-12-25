"""Canonical experiment schema and column mapping."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from experimentiq.exceptions import ValidationError

# Only the randomization unit and the variant label are strictly required.
# The primary metric column is validated by the pipeline. All other columns
# enable additional checks or analyses when present.
REQUIRED_COLUMNS = ["user_id", "variant"]

RECOMMENDED_COLUMNS = [
    "experiment_id",
    "assignment_timestamp",
    "event_timestamp",
    "converted",
    "revenue",
    "session_count",
    "device_type",
    "country",
    "customer_segment",
]

OPTIONAL_COLUMNS = [
    "pre_experiment_revenue",
    "pre_experiment_sessions",
    "pre_experiment_conversions",
    "cluster_id",
    "ratio_numerator",
    "ratio_denominator",
    "event_id",
]

CANONICAL_COLUMNS = REQUIRED_COLUMNS + RECOMMENDED_COLUMNS + OPTIONAL_COLUMNS

NUMERIC_COLUMNS = [
    "converted",
    "revenue",
    "session_count",
    "pre_experiment_revenue",
    "pre_experiment_sessions",
    "pre_experiment_conversions",
    "ratio_numerator",
    "ratio_denominator",
]


def load_table(path: str | Path) -> pd.DataFrame:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".csv":
        return pd.read_csv(path)
    if suffix in {".parquet", ".pq"}:
        return pd.read_parquet(path)
    raise ValidationError(f"Unsupported file type: {suffix}")


def apply_mapping(frame: pd.DataFrame, mapping: dict[str, str] | None = None) -> pd.DataFrame:
    """Rename user columns onto the canonical schema.

    ``mapping`` maps canonical_name -> source_column. Only ``user_id`` and
    ``variant`` must be present after mapping.
    """
    mapped = frame.copy()
    if mapping:
        rename = {
            source: canonical for canonical, source in mapping.items() if source in mapped.columns
        }
        mapped = mapped.rename(columns=rename)
    missing = [col for col in REQUIRED_COLUMNS if col not in mapped.columns]
    if missing:
        raise ValidationError(f"Missing required columns after mapping: {missing}")
    return mapped


def _variant_labels(values: pd.Series) -> pd.Series:
    """Variant labels as text, so that a 0/1 column matches the labels '0' and '1'.

    A numeric column with missing values is read as float; its labels are still
    '0' and '1', not '0.0' and '1.0'.
    """
    if pd.api.types.is_float_dtype(values) and (values.dropna() % 1 == 0).all():
        values = values.astype("Int64")
    return values.astype(object).map(str, na_action="ignore")


def normalize_types(frame: pd.DataFrame, numeric: tuple[str, ...] = ()) -> pd.DataFrame:
    """Return a copy with text variant labels and numbers stored as text parsed.

    ``numeric`` names metric columns beyond the standard schema. A column with
    any value that is not a number is left as it is; see ``non_numeric_example``.
    """
    out = frame.copy()
    if "variant" in out.columns:
        out["variant"] = _variant_labels(out["variant"])
    for column in dict.fromkeys([*NUMERIC_COLUMNS, *numeric]):
        if column not in out.columns or pd.api.types.is_numeric_dtype(out[column]):
            continue
        parsed = pd.to_numeric(out[column], errors="coerce")
        if parsed.isna().sum() == out[column].isna().sum():
            out[column] = parsed
    return out


def non_numeric_example(values: pd.Series) -> str | None:
    """First value that cannot be read as a number, or None for a numeric column."""
    if pd.api.types.is_numeric_dtype(values):
        return None
    bad = values[values.notna() & pd.to_numeric(values, errors="coerce").isna()]
    return None if bad.empty else str(bad.iloc[0])


def infer_mapping(columns: list[str]) -> dict[str, str | None]:
    lowered = {c.lower(): c for c in columns}
    # Aliases are deliberately conservative: a column is only suggested when it
    # has the same meaning. For example, Hillstrom's ``recency`` (months since
    # last purchase) is not a session count and ``zip_code`` (urban/rural) is
    # not a country, so neither is mapped.
    aliases = {
        "experiment_id": ["experiment_id", "exp_id", "experiment"],
        "user_id": ["user_id", "userid", "customer_id", "uid"],
        "variant": ["variant", "treatment", "group", "arm"],
        "assignment_timestamp": ["assignment_timestamp", "assigned_at", "assignment_time"],
        "event_timestamp": ["event_timestamp", "event_time", "timestamp"],
        "converted": ["converted", "conversion"],
        "revenue": ["revenue", "spend", "gmv"],
        "session_count": ["session_count", "sessions"],
        "device_type": ["device_type", "device"],
        "country": ["country", "geo"],
        "customer_segment": ["customer_segment", "history_segment", "segment_name"],
        "pre_experiment_revenue": ["pre_experiment_revenue", "history"],
        "pre_experiment_sessions": ["pre_experiment_sessions"],
        "pre_experiment_conversions": ["pre_experiment_conversions"],
        "cluster_id": ["cluster_id", "cluster"],
        "ratio_numerator": ["ratio_numerator"],
        "ratio_denominator": ["ratio_denominator"],
        "event_id": ["event_id"],
    }
    mapping: dict[str, str | None] = {}
    for canonical, names in aliases.items():
        mapping[canonical] = next((lowered[name] for name in names if name in lowered), None)
    return mapping


def schema_summary(frame: pd.DataFrame) -> dict[str, Any]:
    return {
        "n_rows": int(len(frame)),
        "n_users": int(frame["user_id"].nunique()) if "user_id" in frame.columns else None,
        "columns": list(frame.columns),
        "missing_required": [c for c in REQUIRED_COLUMNS if c not in frame.columns],
    }
