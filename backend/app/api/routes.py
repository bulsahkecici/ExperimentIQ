"""Versioned REST API."""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.session import get_db
from app.models.entities import (
    AnalysisResult,
    AnalysisRun,
    AuditLog,
    Dataset,
    DecisionRecord,
    Experiment,
    PreRegistrationRecord,
    QualityCheck,
    Variant,
)
from app.schemas.api import (
    BayesianRequest,
    CausalRequest,
    CupedRequest,
    DecisionRequest,
    ExperimentCreate,
    FrequentistRequest,
    MappingRequest,
    PowerRequest,
    ReportFormat,
    SampleSizeRequest,
    SequentialRequest,
    SimulationRequest,
)
from app.services.jobs import create_job, get_job, run_job
from experimentiq.bayesian.binary import beta_binomial_ab
from experimentiq.causal.learners import estimate_cate
from experimentiq.data_quality.checks import run_quality_checks
from experimentiq.data_quality.schema import apply_mapping, infer_mapping, load_table
from experimentiq.decision.engine import DecisionPolicy, decide
from experimentiq.design.duration import estimate_duration
from experimentiq.design.power import (
    power_binary,
    power_curve_binary,
    power_curve_continuous,
)
from experimentiq.design.preregistration import create_preregistration
from experimentiq.design.sample_size import sample_size_binary, sample_size_continuous
from experimentiq.exceptions import ValidationError
from experimentiq.frequentist.continuous import mann_whitney, welch_ttest
from experimentiq.frequentist.proportions import two_proportion_ztest
from experimentiq.pipeline import analyze_experiment, check_direction, check_stopping_rule
from experimentiq.reporting.export import export_report
from experimentiq.sequential.monitor import sequential_monitor
from experimentiq.simulation.generator import generate_experiment
from experimentiq.simulation.monte_carlo import run_validation
from experimentiq.types import DecisionLabel, ExperimentStatus
from experimentiq.variance_reduction.cuped import cuped_adjust
from experimentiq.version import __version__

logger = logging.getLogger("experimentiq.api")
router = APIRouter()
settings = get_settings()
REPO_ROOT = Path(__file__).resolve().parents[3]

# Lifecycle. Pre-registration is only possible from DRAFT, before any data
# exist; ARCHIVED is terminal. Re-analysis of a completed experiment is allowed
# and always uses the frozen pre-registration.
S = ExperimentStatus
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    S.DRAFT: {S.PREREGISTERED, S.RUNNING, S.COMPLETED, S.INVALIDATED, S.ARCHIVED},
    S.PREREGISTERED: {S.RUNNING, S.COMPLETED, S.INVALIDATED, S.ARCHIVED},
    S.RUNNING: {S.RUNNING, S.COMPLETED, S.INVALIDATED, S.ARCHIVED},
    S.COMPLETED: {S.RUNNING, S.COMPLETED, S.INVALIDATED, S.ARCHIVED},
    S.INVALIDATED: {S.RUNNING, S.COMPLETED, S.INVALIDATED, S.ARCHIVED},
    S.ARCHIVED: set(),
}

# Settings that define the analysis and the decision. They are frozen into the
# pre-registration and cannot change afterwards.
FROZEN_KEYS = (
    "primary_metric",
    "metric_type",
    "randomization_unit",
    "higher_is_better",
    "control_label",
    "treatment_label",
    "treatment_labels",
    "expected_allocation",
    "alpha",
    "alternative",
    "power",
    "mde",
    "minimum_practical_effect",
    "max_expected_loss",
    "planned_sample_size",
    "stopping_rule",
    "guardrails",
    "prespecified_segments",
    "cuped_covariate",
)


def _transition(experiment: Experiment, new_status: ExperimentStatus) -> None:
    allowed = ALLOWED_TRANSITIONS.get(experiment.status, set())
    if new_status not in allowed:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot move experiment from {experiment.status} to {new_status.value}",
        )
    experiment.status = new_status.value


def _audit(
    db: Session, experiment_id: int, action: str, details: dict[str, Any] | None = None
) -> None:
    db.add(AuditLog(experiment_id=experiment_id, action=action, details=details or {}))
    db.commit()


def _experiment_or_404(db: Session, experiment_id: int) -> Experiment:
    experiment = db.get(Experiment, experiment_id)
    if experiment is None:
        raise HTTPException(status_code=404, detail="Experiment not found")
    return experiment


def _latest(db: Session, model: Any, experiment_id: int) -> Any:
    return (
        db.query(model)
        .filter(model.experiment_id == experiment_id)
        .order_by(model.id.desc())
        .first()
    )


def _current_config(row: Experiment) -> dict[str, Any]:
    """Analysis configuration from the experiment row (not frozen)."""
    config = dict(row.config or {})
    config.update(
        {
            "id": row.id,
            "name": row.name,
            "hypothesis": row.hypothesis,
            "primary_metric": row.primary_metric,
            "metric_type": row.metric_type,
            "randomization_unit": row.randomization_unit,
            "planned_sample_size": row.planned_sample_size or None,
            "alpha": row.alpha,
            "power": row.power,
            "mde": row.mde,
        }
    )
    config.setdefault("control_label", "control")
    config.setdefault("treatment_label", "treatment")
    return config


def _analysis_config(db: Session, row: Experiment) -> dict[str, Any]:
    """Frozen pre-registered configuration when available, else the current one.

    Business projection inputs (traffic, revenue per conversion, margin) are not
    part of the decision rule, so they always come from the current config.
    """
    config = _current_config(row)
    prereg = _latest(db, PreRegistrationRecord, row.id)
    if prereg is None:
        config["preregistered"] = False
        return config
    frozen = dict(prereg.payload.get("decision_criteria", {}).get("frozen_config", {}))
    config.update(frozen)
    config["preregistered"] = True
    config["preregistration_hash"] = prereg.config_hash
    return config


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "experimentiq", "version": __version__}


@router.post("/experiments")
def create_experiment(payload: ExperimentCreate, db: Session = Depends(get_db)) -> dict[str, Any]:
    arms = payload.arms()
    check_stopping_rule(
        payload.config.get("stopping_rule") or "fixed_horizon",
        metric_type=payload.metric_type,
        n_arms=len(arms),
        unit_col=payload.randomization_unit,
        alternative=payload.config.get("alternative") or "two-sided",
    )
    labels = [payload.control_label, *arms]
    allocation = payload.expected_allocation or {label: 1 / len(labels) for label in labels}
    total = sum(allocation.values())
    allocation = {label: share / total for label, share in allocation.items()}
    config = {
        **payload.config,
        "higher_is_better": payload.higher_is_better,
        "control_label": payload.control_label,
        "treatment_label": arms[0],
        "treatment_labels": arms,
        "expected_allocation": allocation,
        "minimum_practical_effect": payload.minimum_practical_effect,
        "guardrails": [g.model_dump() for g in payload.guardrails],
    }
    experiment = Experiment(
        name=payload.name,
        hypothesis=payload.hypothesis,
        primary_metric=payload.primary_metric,
        metric_type=payload.metric_type,
        randomization_unit=payload.randomization_unit,
        planned_sample_size=payload.planned_sample_size,
        alpha=payload.alpha,
        power=payload.power,
        mde=payload.mde,
        config=config,
        status=ExperimentStatus.DRAFT.value,
    )
    db.add(experiment)
    db.commit()
    db.refresh(experiment)
    for label, share in allocation.items():
        db.add(Variant(experiment_id=experiment.id, name=label, allocation=share))
    db.commit()
    _audit(db, experiment.id, "created", payload.model_dump())
    return {"id": experiment.id, "status": experiment.status, "name": experiment.name}


@router.get("/experiments")
def list_experiments(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.query(Experiment).order_by(Experiment.id.desc()).all()
    out = []
    for row in rows:
        run = (
            db.query(AnalysisRun)
            .filter(AnalysisRun.experiment_id == row.id, AnalysisRun.status == "completed")
            .order_by(AnalysisRun.id.desc())
            .first()
        )
        out.append(
            {
                "id": row.id,
                "name": row.name,
                "status": row.status,
                "primary_metric": row.primary_metric,
                "planned_sample_size": row.planned_sample_size,
                "latest_run_id": None if run is None else run.id,
            }
        )
    return out


@router.get("/experiments/{experiment_id}")
def get_experiment(experiment_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    row = _experiment_or_404(db, experiment_id)
    prereg = _latest(db, PreRegistrationRecord, row.id)
    return {
        "id": row.id,
        "name": row.name,
        "hypothesis": row.hypothesis,
        "status": row.status,
        "primary_metric": row.primary_metric,
        "metric_type": row.metric_type,
        "randomization_unit": row.randomization_unit,
        "planned_sample_size": row.planned_sample_size,
        "alpha": row.alpha,
        "power": row.power,
        "mde": row.mde,
        "config": row.config,
        "preregistration_hash": None if prereg is None else prereg.config_hash,
        # Stored file paths stay on the server; the SHA-256 identifies the data.
        "datasets": [
            {
                "id": d.id,
                "filename": d.filename,
                "n_rows": d.n_rows,
                "sha256": d.version,
                "mapping": d.mapping,
            }
            for d in db.query(Dataset).filter(Dataset.experiment_id == row.id).order_by(Dataset.id)
        ],
        "audit_log": [
            {"action": a.action, "details": a.details, "created_at": a.created_at.isoformat()}
            for a in db.query(AuditLog)
            .filter(AuditLog.experiment_id == row.id)
            .order_by(AuditLog.id)
        ],
    }


@router.post("/experiments/{experiment_id}/preregister")
def preregister(experiment_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    row = _experiment_or_404(db, experiment_id)
    if row.status != ExperimentStatus.DRAFT.value:
        raise HTTPException(
            status_code=409,
            detail=f"Only DRAFT experiments can be pre-registered (status: {row.status})",
        )
    if _latest(db, Dataset, row.id) is not None:
        raise HTTPException(
            status_code=409, detail="Pre-registration must happen before any data are uploaded"
        )
    if not row.planned_sample_size:
        raise HTTPException(
            status_code=400, detail="planned_sample_size is required for pre-registration"
        )
    current = _current_config(row)
    if current.get("minimum_practical_effect") is None:
        raise HTTPException(
            status_code=400, detail="minimum_practical_effect is required for pre-registration"
        )
    frozen = {key: current.get(key) for key in FROZEN_KEYS}
    guardrails = frozen.get("guardrails") or []
    config = row.config or {}
    record = create_preregistration(
        hypothesis=row.hypothesis or "Treatment changes the primary metric.",
        primary_metric=row.primary_metric,
        mde=row.mde,
        significance_level=row.alpha,
        statistical_power=row.power,
        planned_sample_size=row.planned_sample_size,
        randomization_unit=row.randomization_unit,
        planned_duration_days=int(config.get("planned_duration_days") or 14),
        stopping_rule=config.get("stopping_rule") or "fixed_horizon",
        inclusion_criteria=config.get("inclusion_criteria", "All assigned users"),
        exclusion_criteria=config.get("exclusion_criteria", "None"),
        guardrail_metrics=[g["metric"] for g in guardrails],
        guardrail_thresholds={g["metric"]: g["margin"] for g in guardrails},
        decision_criteria={"frozen_config": frozen},
    )
    db.add(
        PreRegistrationRecord(
            experiment_id=row.id, payload=record.to_dict(), config_hash=record.config_hash
        )
    )
    _transition(row, ExperimentStatus.PREREGISTERED)
    db.commit()
    _audit(db, row.id, "preregistered", {"config_hash": record.config_hash})
    return record.to_dict()


@router.post("/experiments/{experiment_id}/archive")
def archive_experiment(experiment_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Close an experiment for good. Archived experiments accept no data or analyses."""
    row = _experiment_or_404(db, experiment_id)
    _transition(row, ExperimentStatus.ARCHIVED)
    db.commit()
    _audit(db, row.id, "archived")
    return {"id": row.id, "status": row.status}


def _store_dataset(
    db: Session, experiment: Experiment, filename: str, content: bytes
) -> tuple[Dataset, pd.DataFrame]:
    suffix = Path(filename).suffix.lower()
    if suffix not in {".csv", ".parquet"}:
        raise HTTPException(status_code=400, detail="Only CSV and Parquet uploads are supported")
    digest = hashlib.sha256(content).hexdigest()
    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    # Content-addressed name: a new upload never overwrites an earlier dataset.
    dest = upload_dir / f"exp{experiment.id}_{digest[:16]}{suffix}"
    dest.write_bytes(content)
    try:
        frame = load_table(dest)
    except Exception as exc:  # noqa: BLE001 - any parser failure is a client error
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"Could not parse {filename}: {exc}") from exc
    mapping = infer_mapping(list(frame.columns))
    dataset = Dataset(
        experiment_id=experiment.id,
        filename=Path(filename).name,
        path=str(dest),
        n_rows=int(len(frame)),
        mapping={k: v for k, v in mapping.items() if v},
        version=digest,
    )
    db.add(dataset)
    _transition(experiment, ExperimentStatus.RUNNING)
    db.commit()
    db.refresh(dataset)
    return dataset, frame


@router.post("/experiments/{experiment_id}/upload")
async def upload_dataset(
    experiment_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    experiment = _experiment_or_404(db, experiment_id)
    if experiment.status == ExperimentStatus.ARCHIVED.value:
        raise HTTPException(status_code=409, detail="Archived experiments cannot receive data")
    max_bytes = settings.max_upload_mb * 1024 * 1024
    content = await file.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise HTTPException(status_code=413, detail=f"File exceeds {settings.max_upload_mb} MB")
    dataset, frame = _store_dataset(db, experiment, file.filename or "upload.csv", content)
    _audit(
        db,
        experiment_id,
        "dataset_uploaded",
        {"dataset_id": dataset.id, "n_rows": dataset.n_rows, "sha256": dataset.version},
    )
    return {
        "dataset_id": dataset.id,
        "n_rows": dataset.n_rows,
        "sha256": dataset.version,
        "columns": list(frame.columns),
        "suggested_mapping": infer_mapping(list(frame.columns)),
    }


@router.post("/experiments/{experiment_id}/map")
def map_dataset(
    experiment_id: int, payload: MappingRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    dataset = _latest(db, Dataset, experiment_id)
    if dataset is None:
        raise HTTPException(status_code=404, detail="No dataset uploaded")
    dataset.mapping = {k: v for k, v in payload.mapping.items() if v}
    db.commit()
    _audit(db, experiment_id, "mapping_updated", payload.mapping)
    return {"dataset_id": dataset.id, "mapping": dataset.mapping}


def _load_mapped(db: Session, experiment_id: int) -> tuple[pd.DataFrame, Dataset]:
    dataset = _latest(db, Dataset, experiment_id)
    if dataset is None:
        raise HTTPException(status_code=400, detail="Upload a dataset first")
    if not Path(dataset.path).exists():
        raise HTTPException(
            status_code=410, detail="The stored dataset file is missing; upload it again"
        )
    frame = load_table(dataset.path)
    return apply_mapping(frame, dataset.mapping), dataset


@router.post("/experiments/{experiment_id}/validate")
def validate_experiment(experiment_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    experiment = _experiment_or_404(db, experiment_id)
    frame, _ = _load_mapped(db, experiment_id)
    config = _analysis_config(db, experiment)
    metric = config["primary_metric"]
    quality = run_quality_checks(
        frame,
        expected_allocation=config.get("expected_allocation"),
        randomization_unit=config.get("randomization_unit", "user_id"),
        primary_metric=None if config["metric_type"] == "ratio" else metric,
        binary_metrics=(metric,) if config["metric_type"] == "binary" else (),
    )
    db.add(QualityCheck(experiment_id=experiment_id, payload=quality))
    if quality["blocks_decision"]:
        _transition(experiment, ExperimentStatus.INVALIDATED)
    db.commit()
    _audit(db, experiment_id, "validated", {"passed": quality["passed"]})
    return quality


def _prior_looks(db: Session, experiment_id: int) -> list[dict[str, int]]:
    """Cumulative counts of the looks already taken in a group-sequential design."""
    rows = (
        db.query(AnalysisResult)
        .join(AnalysisRun, AnalysisResult.run_id == AnalysisRun.id)
        .filter(AnalysisRun.experiment_id == experiment_id, AnalysisRun.status == "completed")
        .order_by(AnalysisRun.id)
    )
    looks = [(row.payload["analysis"].get("sequential") or {}).get("current_look") for row in rows]
    return [look for look in looks if look]


@router.post("/experiments/{experiment_id}/analyze")
def analyze(experiment_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    experiment = _experiment_or_404(db, experiment_id)
    if experiment.status == ExperimentStatus.ARCHIVED.value:
        raise HTTPException(status_code=409, detail="Archived experiments cannot be re-analysed")
    frame, dataset = _load_mapped(db, experiment_id)
    config = _analysis_config(db, experiment)
    config["data_version"] = dataset.version or "unknown"
    run = AnalysisRun(
        experiment_id=experiment_id, status="running", progress=0.0, seed=settings.random_seed
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    try:
        result = analyze_experiment(
            frame,
            experiment=config,
            seed=settings.random_seed,
            prior_looks=_prior_looks(db, experiment_id),
        )
    except Exception as exc:
        run.status = "failed"
        db.commit()
        logger.warning("experiment %s: run %s failed: %s", experiment_id, run.id, exc)
        raise
    db.add(AnalysisResult(run_id=run.id, payload=result))
    db.add(
        DecisionRecord(
            experiment_id=experiment_id,
            label=result["decision"]["label"],
            payload=result["decision"],
        )
    )
    run.status = "completed"
    run.progress = 1.0
    if not result["quality"]["passed"]:
        status = ExperimentStatus.INVALIDATED
    elif (
        result["analysis"]["sequential"]
        and result["decision"]["label"] == DecisionLabel.CONTINUE_EXPERIMENT.value
    ):
        status = ExperimentStatus.RUNNING  # an interim look; more data are expected
    else:
        status = ExperimentStatus.COMPLETED
    _transition(experiment, status)
    db.commit()
    _audit(
        db, experiment_id, "analyzed", {"run_id": run.id, "decision": result["decision"]["label"]}
    )
    logger.info(
        "experiment %s: run %s completed, decision %s",
        experiment_id,
        run.id,
        result["decision"]["label"],
    )
    return {"run_id": run.id, **result}


@router.get("/experiments/{experiment_id}/results")
def get_results(experiment_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    run = (
        db.query(AnalysisRun)
        .filter(AnalysisRun.experiment_id == experiment_id, AnalysisRun.status == "completed")
        .order_by(AnalysisRun.id.desc())
        .first()
    )
    if run is None:
        raise HTTPException(status_code=404, detail="No completed analysis")
    result = db.query(AnalysisResult).filter(AnalysisResult.run_id == run.id).first()
    return {"run_id": run.id, "experiment_id": experiment_id, **(result.payload if result else {})}


REPORT_MEDIA = {
    "json": ("application/json", "json"),
    "markdown": ("text/markdown", "md"),
    "html": ("text/html", "html"),
    "csv": ("text/csv", "csv"),
    "pdf": ("application/pdf", "pdf"),
}


@router.get("/experiments/{experiment_id}/report")
def download_report(
    experiment_id: int, fmt: ReportFormat = "json", db: Session = Depends(get_db)
) -> Response:
    payload = get_results(experiment_id, db)
    report = payload.get("report")
    if not report:
        raise HTTPException(status_code=404, detail="Report not available")
    content = export_report(report, fmt)
    media, extension = REPORT_MEDIA[fmt]
    body = content if isinstance(content, bytes) else str(content).encode()
    return Response(
        content=body,
        media_type=media,
        headers={
            "Content-Disposition": f'attachment; filename="experimentiq-{experiment_id}.{extension}"'
        },
    )


def _oriented(value: float | None, higher_is_better: bool) -> float | None:
    """The MDE is an improvement size; for lower-is-better metrics it is a reduction."""
    if value is None:
        return None
    return abs(value) if higher_is_better else -abs(value)


@router.post("/design/sample-size")
def design_sample_size(payload: SampleSizeRequest) -> dict[str, Any]:
    check_direction(payload.alternative, payload.higher_is_better)
    sign = 1.0 if payload.higher_is_better else -1.0
    mde_absolute = _oriented(payload.mde_absolute, payload.higher_is_better)
    mde_relative = _oriented(payload.mde_relative, payload.higher_is_better)
    if payload.metric_type == "binary":
        if payload.baseline_rate is None:
            raise ValidationError("baseline_rate is required for binary metrics")
        result = sample_size_binary(
            baseline_rate=payload.baseline_rate,
            mde_absolute=mde_absolute,
            mde_relative=mde_relative,
            alpha=payload.alpha,
            power=payload.power,
            alternative=payload.alternative,
            allocation=payload.allocation,
            n_variants=payload.n_variants,
        )
        result["power_curve"] = power_curve_binary(
            payload.baseline_rate,
            result["n_control"],
            result["n_treatment"],
            mde_grid=[sign * x / 1000 for x in range(0, 51)],
            alpha=result["alpha_per_comparison"],
            alternative=payload.alternative,
        )
    else:
        if payload.baseline_mean is None or payload.std is None:
            raise ValidationError("baseline_mean and std are required for continuous metrics")
        result = sample_size_continuous(
            baseline_mean=payload.baseline_mean,
            std=payload.std,
            mde_absolute=mde_absolute,
            mde_relative=mde_relative,
            alpha=payload.alpha,
            power=payload.power,
            alternative=payload.alternative,
            allocation=payload.allocation,
            n_variants=payload.n_variants,
        )
        # Twice the planned effect shows the whole rise of the curve.
        step = result["mde_absolute"] / 25
        result["power_curve"] = power_curve_continuous(
            payload.std,
            result["n_control"],
            result["n_treatment"],
            mde_grid=[sign * step * i for i in range(51)],
            alpha=result["alpha_per_comparison"],
            alternative=payload.alternative,
        )
    for row in result["power_curve"]:
        row["improvement"] = sign * row["mde_absolute"]
    result["higher_is_better"] = payload.higher_is_better
    if payload.daily_traffic:
        result["duration"] = estimate_duration(result["n_total"], payload.daily_traffic)
    return result


@router.post("/design/power")
def design_power(payload: PowerRequest) -> dict[str, Any]:
    return power_binary(**payload.model_dump())


@router.post("/analysis/frequentist")
def analysis_frequentist(payload: FrequentistRequest) -> dict[str, Any]:
    if payload.metric_type == "binary":
        result = two_proportion_ztest(
            payload.control, payload.treatment, alternative=payload.alternative
        )
    elif payload.method == "mann_whitney":
        result = mann_whitney(payload.control, payload.treatment, alternative=payload.alternative)
    else:
        result = welch_ttest(payload.control, payload.treatment, alternative=payload.alternative)
    return result.to_dict()


@router.post("/analysis/bayesian")
def analysis_bayesian(payload: BayesianRequest) -> dict[str, Any]:
    return beta_binomial_ab(**payload.model_dump())


def _require_columns(frame: pd.DataFrame, columns: list[str]) -> None:
    missing = [c for c in columns if c not in frame.columns]
    if missing:
        raise ValidationError(f"records are missing columns: {missing}")


@router.post("/analysis/cuped")
def analysis_cuped(payload: CupedRequest) -> dict[str, Any]:
    frame = pd.DataFrame(payload.records)
    _require_columns(frame, ["variant", payload.outcome, payload.covariate])
    return cuped_adjust(frame, outcome=payload.outcome, covariate=payload.covariate)


@router.post("/analysis/sequential")
def analysis_sequential(payload: SequentialRequest) -> dict[str, Any]:
    looks = [look.model_dump() for look in payload.looks]
    return sequential_monitor(
        looks,
        payload.planned_n_total,
        alpha=payload.alpha,
        futility_z=payload.futility_z,
        higher_is_better=payload.higher_is_better,
    )


@router.post("/analysis/causal")
def analysis_causal(payload: CausalRequest) -> dict[str, Any]:
    frame = pd.DataFrame(payload.records)
    _require_columns(frame, [payload.outcome, payload.treatment_col, *payload.features])
    return estimate_cate(
        frame, payload.outcome, payload.treatment_col, payload.features, method=payload.method
    )


@router.post("/analysis/decision")
def analysis_decision(payload: DecisionRequest) -> dict[str, Any]:
    decision = decide(
        quality=payload.quality,
        frequentist=payload.frequentist,
        bayesian=payload.bayesian,
        guardrails=payload.guardrails,
        planned_sample_size=payload.planned_sample_size,
        observed_sample_size=payload.observed_sample_size,
        policy=DecisionPolicy(**payload.policy.model_dump()),
        sequential=payload.sequential,
        preregistered=payload.preregistered,
        higher_is_better=payload.higher_is_better,
    )
    return decision.to_dict()


@router.post("/simulation/run", status_code=202)
def simulation_run(payload: SimulationRequest, background: BackgroundTasks) -> dict[str, Any]:
    """Start a Monte Carlo validation run; poll ``/jobs/{job_id}`` for the result."""
    if payload.mode == "full" and not settings.allow_full_simulation:
        raise HTTPException(
            status_code=403,
            detail="Full validation is long-running; run `make benchmark-full` from the CLI instead",
        )
    job_id = create_job("simulation")
    background.add_task(
        run_job, job_id, lambda: run_validation(mode=payload.mode, seed=payload.seed)
    )
    return {"job_id": job_id, "status": "queued"}


@router.get("/jobs/{job_id}")
def job_status(job_id: str) -> dict[str, Any]:
    job = get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@router.get("/benchmarks")
def benchmarks() -> dict[str, Any]:
    # Prefer the full-mode run (more repetitions, smaller Monte Carlo error).
    for name in ("validation_full.json", "validation_quick.json"):
        path = REPO_ROOT / "reports" / name
        if path.exists():
            return json.loads(path.read_text())
    return {"status": "not_run", "message": "Run make benchmark to generate results."}


DEMO_CONFIG = {
    "monthly_users": 120000,
    "revenue_per_conversion": 32,
    "gross_margin": 0.6,
    "planned_duration_days": 14,
    "stopping_rule": "fixed_horizon",
}


@router.post("/demo/seed")
def seed_demo(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Create a pre-registered demo experiment with synthetic data.

    The data are written to the upload directory under a content hash, never to
    the tracked ``data/synthetic`` sample.
    """
    # Powered (80%) to show the effect exceeds the practical threshold: the
    # decision rule requires the CI lower bound to clear 0.01, so the design
    # targets 0.025 - 0.01 = 0.015 above baseline.
    planned = sample_size_binary(0.10, mde_absolute=0.015, power=0.8)["n_total"]
    created = create_experiment(
        ExperimentCreate(
            name="Demo checkout conversion",
            hypothesis="The new checkout increases conversion.",
            primary_metric="converted",
            metric_type="binary",
            planned_sample_size=planned,
            mde=0.025,
            minimum_practical_effect=0.01,
            expected_allocation={"control": 0.5, "treatment": 0.5},
            guardrails=[{"metric": "session_count", "margin": 0.15, "higher_is_better": True}],
            config=DEMO_CONFIG,
        ),
        db,
    )
    experiment = _experiment_or_404(db, created["id"])
    preregister(experiment.id, db)
    frame = generate_experiment(
        n_users=planned, absolute_effect=0.025, scenario="positive", seed=42
    )
    dataset, _ = _store_dataset(
        db, experiment, "demo_experiment.csv", frame.to_csv(index=False).encode()
    )
    _audit(
        db,
        experiment.id,
        "dataset_uploaded",
        {"dataset_id": dataset.id, "demo": True, "sha256": dataset.version},
    )
    return {
        "experiment_id": experiment.id,
        "dataset_id": dataset.id,
        "sha256": dataset.version,
        "n_rows": dataset.n_rows,
    }
