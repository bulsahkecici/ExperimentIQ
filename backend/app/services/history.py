"""What was analysed before, and whether new data may still change the result.

A pre-registered experiment gets one confirmatory result. Interim results
(``CONTINUE_EXPERIMENT``) may be followed by more data; after any other valid decision
the experiment is concluded, and only the same data can be analysed again.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.entities import AnalysisResult, AnalysisRun, Dataset
from experimentiq.data_quality.schema import apply_mapping, load_table
from experimentiq.sequential.integrity import check_continuation
from experimentiq.types import DecisionLabel

SHA256_LENGTH = 64
IDENTITY_COLUMNS = ("user_id", "variant", "ratio_numerator", "ratio_denominator")


@dataclass(frozen=True, slots=True)
class PastAnalysis:
    run_id: int
    label: str
    sha256: str
    mapping: dict[str, str] | None
    look: dict[str, Any] | None
    role: str | None

    @property
    def valid(self) -> bool:
        return self.label != DecisionLabel.INVALID_EXPERIMENT.value

    @property
    def concluded(self) -> bool:
        return self.valid and self.label != DecisionLabel.CONTINUE_EXPERIMENT.value

    def used(self, dataset: Dataset) -> bool:
        same_columns = self.mapping is None or self.mapping == dataset.mapping
        return self.sha256 == dataset.version and same_columns


def past_analyses(db: Session, experiment_id: int) -> list[PastAnalysis]:
    """Completed analyses, oldest first."""
    rows = (
        db.query(AnalysisResult)
        .join(AnalysisRun, AnalysisResult.run_id == AnalysisRun.id)
        .filter(AnalysisRun.experiment_id == experiment_id, AnalysisRun.status == "completed")
        .order_by(AnalysisRun.id)
    )
    analyses = []
    for row in rows:
        payload = row.payload
        # Results stored before version 0.4 name their data only in the report.
        report = (payload.get("report") or {}).get("reproducibility") or {}
        data = payload.get("data") or {"sha256": report.get("data_version", "")}
        sequential = (payload.get("analysis") or {}).get("sequential") or {}
        analyses.append(
            PastAnalysis(
                run_id=row.run_id,
                label=payload["decision"]["label"],
                sha256=data["sha256"],
                mapping=data.get("mapping"),
                look=sequential.get("current_look"),
                role=payload.get("analysis_role"),
            )
        )
    return analyses


def is_concluded(analyses: list[PastAnalysis]) -> bool:
    return any(a.concluded for a in analyses)


def load_dataset(dataset: Dataset) -> pd.DataFrame:
    """Read a stored dataset after checking that the file is the one that was uploaded.

    The first releases stored a plain label such as ``v1`` instead of a hash; those
    files cannot be checked.
    """
    path = Path(dataset.path)
    hashed = len(dataset.version or "") == SHA256_LENGTH
    if hashed and hashlib.sha256(path.read_bytes()).hexdigest() != dataset.version:
        raise HTTPException(
            status_code=409,
            detail=f"The stored file of dataset {dataset.id} no longer matches its SHA-256",
        )
    return apply_mapping(load_table(path), dataset.mapping)


def analysis_role(
    db: Session,
    experiment_id: int,
    dataset: Dataset,
    frame: pd.DataFrame,
    config: dict[str, Any],
) -> str:
    """Role of analysing ``dataset`` now, or an error when the plan does not allow it.

    ``reanalysis`` repeats an earlier analysis of the same data and columns.
    ``confirmatory`` is a new analysis under a pre-registered plan; the caller renames it
    to ``interim`` or ``invalid`` when the result does not conclude the experiment.
    """
    if not config["preregistered"]:
        return "exploratory"
    analyses = [a for a in past_analyses(db, experiment_id) if a.valid]
    if any(a.used(dataset) for a in analyses):
        return "reanalysis"
    if not analyses:
        return "confirmatory"
    latest = [a for a in analyses if a.role != "reanalysis"][-1]
    metric = str(config["primary_metric"])
    unit = str(config.get("randomization_unit") or "user_id")
    if latest.mapping is not None:
        for column in (*IDENTITY_COLUMNS, metric, unit):
            before = latest.mapping.get(column, column)
            now = dataset.mapping.get(column, column)
            if before != now:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"'{column}' was read from column '{before}' in the earlier analysis "
                        f"and cannot be changed to '{now}'"
                    ),
                )
    stored = (
        db.query(Dataset)
        .filter(Dataset.experiment_id == experiment_id, Dataset.version == latest.sha256)
        .order_by(Dataset.id.desc())
        .first()
    )
    if stored is None or not Path(stored.path).exists():
        raise HTTPException(
            status_code=409,
            detail="The data of the earlier analysis are gone, so the new data cannot be compared",
        )
    binary = metric if config["metric_type"] == "binary" else None
    check_continuation(load_dataset(stored), frame, binary_outcome=binary)
    if is_concluded(analyses):
        raise HTTPException(
            status_code=409,
            detail=(
                f"This pre-registered experiment is concluded ({latest.label}). New data cannot "
                "change its result; create a new experiment to test them."
            ),
        )
    return "confirmatory"
