from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_experiment_and_analysis_endpoints():
    created = client.post(
        "/api/v1/experiments",
        json={
            "name": "endpoints",
            "hypothesis": "h",
            "planned_sample_size": 100,
            "mde": 0.02,
            "minimum_practical_effect": 0.01,
        },
    )
    experiment_id = created.json()["id"]
    listed = client.get("/api/v1/experiments")
    assert listed.status_code == 200
    detail = client.get(f"/api/v1/experiments/{experiment_id}")
    assert detail.status_code == 200
    prereg = client.post(f"/api/v1/experiments/{experiment_id}/preregister")
    assert prereg.status_code == 200
    power = client.post(
        "/api/v1/design/power",
        json={"baseline_rate": 0.1, "treatment_rate": 0.12, "n_control": 1000, "n_treatment": 1000},
    )
    assert power.status_code == 200
    freq = client.post(
        "/api/v1/analysis/frequentist",
        json={
            "metric_type": "binary",
            "control": [0, 1, 0, 1, 0, 0],
            "treatment": [1, 1, 0, 1, 1, 0],
        },
    )
    assert freq.status_code == 200
    missing = client.get("/api/v1/experiments/99999")
    assert missing.status_code == 404
    bench = client.get("/api/v1/benchmarks")
    assert bench.status_code == 200
