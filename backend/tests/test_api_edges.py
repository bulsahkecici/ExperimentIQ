"""Error paths and less common requests of the API."""

import io
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from app.api import routes
from app.main import app
from app.services import jobs
from experimentiq.simulation.generator import generate_experiment

client = TestClient(app, raise_server_exceptions=False)
API = "/api/v1"


def _create() -> int:
    response = client.post(
        f"{API}/experiments",
        json={"name": "edges", "planned_sample_size": 2000, "minimum_practical_effect": 0.01},
    )
    assert response.status_code == 200, response.text
    return response.json()["id"]


def _upload(experiment_id: int, n_users: int = 400) -> dict:
    frame = generate_experiment(n_users=n_users, seed=2)
    body = io.BytesIO(frame.to_csv(index=False).encode())
    response = client.post(
        f"{API}/experiments/{experiment_id}/upload", files={"file": ("d.csv", body, "text/csv")}
    )
    assert response.status_code == 200, response.text
    return response.json()


# --- Lifecycle ----------------------------------------------------------------------


def test_archived_experiment_accepts_no_data_analysis_or_second_archive():
    experiment_id = _create()
    _upload(experiment_id)
    archived = client.post(f"{API}/experiments/{experiment_id}/archive")
    assert archived.status_code == 200
    assert archived.json()["status"] == "ARCHIVED"

    frame = generate_experiment(n_users=50, seed=3)
    body = io.BytesIO(frame.to_csv(index=False).encode())
    upload = client.post(
        f"{API}/experiments/{experiment_id}/upload", files={"file": ("d.csv", body, "text/csv")}
    )
    assert upload.status_code == 409
    assert client.post(f"{API}/experiments/{experiment_id}/analyze").status_code == 409
    again = client.post(f"{API}/experiments/{experiment_id}/archive")
    assert again.status_code == 409
    assert "Cannot move experiment from ARCHIVED" in again.json()["detail"]
    detail = client.get(f"{API}/experiments/{experiment_id}").json()
    assert detail["audit_log"][-1]["action"] == "archived"


def test_archive_of_unknown_experiment_is_404():
    assert client.post(f"{API}/experiments/999999/archive").status_code == 404


# --- Uploads and mapping ------------------------------------------------------------


def test_upload_rejects_unsupported_types_and_oversized_files(monkeypatch):
    experiment_id = _create()
    text = client.post(
        f"{API}/experiments/{experiment_id}/upload",
        files={"file": ("notes.txt", io.BytesIO(b"user_id,variant\n"), "text/plain")},
    )
    assert text.status_code == 400

    monkeypatch.setattr(routes.settings, "max_upload_mb", 0)
    big = client.post(
        f"{API}/experiments/{experiment_id}/upload",
        files={"file": ("d.csv", io.BytesIO(b"user_id,variant\nu1,control\n"), "text/csv")},
    )
    assert big.status_code == 413


def test_mapping_requires_a_dataset_and_is_stored_without_empty_entries():
    experiment_id = _create()
    assert (
        client.post(
            f"{API}/experiments/{experiment_id}/map", json={"mapping": {"user_id": "uid"}}
        ).status_code
        == 404
    )
    _upload(experiment_id)
    response = client.post(
        f"{API}/experiments/{experiment_id}/map",
        json={"mapping": {"user_id": "user_id", "variant": "variant", "revenue": ""}},
    )
    assert response.status_code == 200
    assert response.json()["mapping"] == {"user_id": "user_id", "variant": "variant"}


def test_validation_needs_an_upload_and_the_stored_file():
    experiment_id = _create()
    assert client.post(f"{API}/experiments/{experiment_id}/validate").status_code == 400

    uploaded = _upload(experiment_id)
    detail = client.get(f"{API}/experiments/{experiment_id}").json()
    [dataset] = detail["datasets"]
    assert dataset["sha256"] == uploaded["sha256"]
    assert "path" not in dataset  # server paths are not exposed
    # Simulate the stored file disappearing from disk (content-addressed name).
    next(
        Path(routes.settings.upload_dir).rglob(f"exp{experiment_id}_{uploaded['sha256'][:16]}*")
    ).unlink()
    assert client.post(f"{API}/experiments/{experiment_id}/validate").status_code == 410


def test_results_and_report_need_a_completed_analysis():
    experiment_id = _create()
    assert client.get(f"{API}/experiments/{experiment_id}/results").status_code == 404
    assert client.get(f"{API}/experiments/{experiment_id}/report").status_code == 404


# --- Stateless endpoints ------------------------------------------------------------


def test_sample_size_validates_required_inputs():
    binary = client.post(
        f"{API}/design/sample-size", json={"metric_type": "binary", "mde_absolute": 0.01}
    )
    assert binary.status_code == 400
    continuous = client.post(
        f"{API}/design/sample-size", json={"metric_type": "continuous", "mde_absolute": 1.0}
    )
    assert continuous.status_code == 400


def test_continuous_sample_size_with_duration():
    response = client.post(
        f"{API}/design/sample-size",
        json={
            "metric_type": "continuous",
            "baseline_mean": 50,
            "std": 20,
            "mde_absolute": 2,
            "daily_traffic": 500,
        },
    )
    assert response.status_code == 200
    body = response.json()
    # Two-sample normal approximation: 2 * (z_.975 + z_.8)^2 * sigma^2 / delta^2 per arm.
    assert body["n_control"] == 1570
    at_mde = body["power_curve"][25]
    assert at_mde["improvement"] == 2
    assert abs(at_mde["power"] - 0.8) < 0.001
    assert body["duration"]["raw_days"] == body["n_total"] / 500
    assert body["duration"]["planned_days"] >= 7  # rounded up to a full weekly cycle


def test_frequentist_endpoint_runs_welch_and_mann_whitney():
    rng = np.random.default_rng(0)
    control = rng.normal(10, 2, 200).tolist()
    treatment = rng.normal(11, 2, 200).tolist()
    welch = client.post(
        f"{API}/analysis/frequentist",
        json={"metric_type": "continuous", "control": control, "treatment": treatment},
    ).json()
    mw = client.post(
        f"{API}/analysis/frequentist",
        json={
            "metric_type": "continuous",
            "control": control,
            "treatment": treatment,
            "method": "mann_whitney",
        },
    ).json()
    assert welch["method"].startswith("welch")
    assert mw["method"].startswith("mann_whitney")
    assert welch["p_value"] < 0.001 and mw["p_value"] < 0.001


def test_cuped_and_causal_endpoints_report_missing_columns():
    records = [{"variant": "control", "revenue": 1.0}] * 4
    cuped = client.post(f"{API}/analysis/cuped", json={"records": records})
    assert cuped.status_code == 400
    assert "pre_experiment_revenue" in cuped.json()["detail"]

    causal_records = [{"converted": 0, "treatment": i % 2} for i in range(20)]
    causal = client.post(
        f"{API}/analysis/causal", json={"records": causal_records, "features": ["age"]}
    )
    assert causal.status_code == 400
    assert "age" in causal.json()["detail"]


def test_cuped_and_causal_endpoints_return_estimates():
    frame = generate_experiment(n_users=600, seed=4)
    records = frame[["variant", "revenue", "pre_experiment_revenue"]].to_dict(orient="records")
    cuped = client.post(f"{API}/analysis/cuped", json={"records": records})
    assert cuped.status_code == 200
    assert "theta" in cuped.json()

    frame["treatment"] = (frame["variant"] == "treatment").astype(int)
    causal_records = frame[["converted", "treatment", "pre_experiment_sessions"]].to_dict(
        orient="records"
    )
    causal = client.post(
        f"{API}/analysis/causal",
        json={"records": causal_records, "features": ["pre_experiment_sessions"]},
    )
    assert causal.status_code == 200, causal.text
    assert "ate_holdout_mean_cate" in causal.json()


# --- Jobs ---------------------------------------------------------------------------


def test_unknown_job_is_404():
    assert client.get(f"{API}/jobs/does-not-exist").status_code == 404


def test_failed_job_records_the_error():
    job_id = jobs.create_job("unit")

    def boom() -> dict:
        raise RuntimeError("simulation failed")

    jobs.run_job(job_id, boom)
    job = client.get(f"{API}/jobs/{job_id}").json()
    assert job["status"] == "failed"
    assert job["error"] == "simulation failed"


def test_job_store_evicts_the_oldest_job_when_full(monkeypatch):
    monkeypatch.setattr(jobs, "MAX_JOBS", 2)
    monkeypatch.setattr(jobs, "JOBS", {})
    first = jobs.create_job("a")
    jobs.create_job("b")
    jobs.create_job("c")
    assert jobs.get_job(first) is None
    assert len(jobs.JOBS) == 2
