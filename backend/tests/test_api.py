from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health():
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_sample_size_endpoint():
    response = client.post(
        "/api/v1/design/sample-size",
        json={
            "metric_type": "binary",
            "baseline_rate": 0.1,
            "mde_absolute": 0.02,
            "daily_traffic": 5000,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["n_total"] > 0
    assert "duration" in body


def test_create_upload_analyze_flow(tmp_path):
    created = client.post(
        "/api/v1/experiments",
        json={"name": "api-flow", "hypothesis": "lift", "planned_sample_size": 400},
    )
    assert created.status_code == 200
    experiment_id = created.json()["id"]
    demo = client.post("/api/v1/demo/seed")
    # Use generated demo file through a dedicated experiment
    experiment_id = demo.json()["experiment_id"]
    quality = client.post(f"/api/v1/experiments/{experiment_id}/validate")
    assert quality.status_code == 200
    analyzed = client.post(f"/api/v1/experiments/{experiment_id}/analyze")
    assert analyzed.status_code == 200
    body = analyzed.json()
    assert "decision" in body
    results = client.get(f"/api/v1/experiments/{experiment_id}/results")
    assert results.status_code == 200
    report = client.get(f"/api/v1/experiments/{experiment_id}/report?fmt=markdown")
    assert report.status_code == 200
    assert "ExperimentIQ" in report.text


def test_bayesian_and_decision_endpoints():
    bayes = client.post(
        "/api/v1/analysis/bayesian",
        json={
            "conversions_control": 20,
            "n_control": 200,
            "conversions_treatment": 35,
            "n_treatment": 200,
        },
    )
    assert bayes.status_code == 200
    decision = client.post(
        "/api/v1/analysis/decision",
        json={
            "quality": {"blocks_decision": False, "passed": True},
            "frequentist": {"p_value": 0.2, "estimate": 0.01, "ci": {"low": -0.01, "high": 0.03}},
            "planned_sample_size": 100,
            "observed_sample_size": 100,
        },
    )
    assert decision.status_code == 200
    assert decision.json()["label"] in {"INCONCLUSIVE", "CONTINUE_EXPERIMENT", "DO_NOT_SHIP"}
