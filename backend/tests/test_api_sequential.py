"""An experiment with interim looks, from pre-registration to the stop."""

import io

from fastapi.testclient import TestClient

from app.main import app
from experimentiq.simulation.generator import generate_experiment

client = TestClient(app, raise_server_exceptions=False)
API = "/api/v1/experiments"


def _payload(**overrides) -> dict:
    return {
        "name": "sequential",
        "planned_sample_size": 12000,
        "minimum_practical_effect": 0.005,
        "config": {"stopping_rule": "obrien_fleming"},
        **overrides,
    }


def _analyze(experiment_id: int, frame) -> dict:
    content = io.BytesIO(frame.to_csv(index=False).encode())
    upload = client.post(
        f"{API}/{experiment_id}/upload", files={"file": ("d.csv", content, "text/csv")}
    )
    assert upload.status_code == 200, upload.text
    response = client.post(f"{API}/{experiment_id}/analyze")
    return {"code": response.status_code, "body": response.json()}


def test_interim_looks_reach_the_decision():
    experiment_id = client.post(API, json=_payload()).json()["id"]
    prereg = client.post(f"{API}/{experiment_id}/preregister").json()
    assert prereg["stopping_rule"] == "obrien_fleming"
    frozen = prereg["decision_criteria"]["frozen_config"]
    assert frozen["stopping_rule"] == "obrien_fleming"

    frame = generate_experiment(n_users=12000, absolute_effect=0.04, scenario="positive", seed=9)
    first = _analyze(experiment_id, frame.iloc[:2400])["body"]
    assert first["decision"]["label"] == "CONTINUE_EXPERIMENT"
    assert client.get(f"{API}/{experiment_id}").json()["status"] == "RUNNING"
    client.post(f"{API}/{experiment_id}/analyze")  # same data: still one look

    second = _analyze(experiment_id, frame.iloc[:8400])["body"]
    looks = second["analysis"]["sequential"]["interim_looks"]
    assert [look["status"] for look in looks] == ["continue", "stop_efficacy"]
    assert second["decision"]["label"] == "SHIP"
    assert client.get(f"{API}/{experiment_id}").json()["status"] == "COMPLETED"

    smaller = _analyze(experiment_id, frame.iloc[:3000])
    assert smaller["code"] == 400
    assert "cumulative" in smaller["body"]["detail"]


def test_unsupported_sequential_plans_are_rejected():
    for overrides in (
        {"treatment_labels": ["a", "b"]},
        {"metric_type": "continuous"},
        {"config": {"stopping_rule": "when it looks good"}},
    ):
        assert client.post(API, json=_payload(**overrides)).status_code == 400


def test_decision_endpoint_accepts_a_sequential_result():
    evidence = {
        "quality": {"passed": True, "blocks_decision": False},
        "frequentist": {"p_value": 0.03, "estimate": -0.03, "ci": {"low": -0.05, "high": -0.01}},
        "planned_sample_size": 1000,
        "observed_sample_size": 500,
        "policy": {"minimum_practical_effect": 0.005},
        "preregistered": True,
        "higher_is_better": False,
    }
    url = "/api/v1/analysis/decision"
    assert client.post(url, json=evidence).json()["label"] == "CONTINUE_EXPERIMENT"
    evidence["sequential"] = {"decision": "STOP_EFFICACY"}
    assert client.post(url, json=evidence).json()["label"] == "SHIP"


def test_preregistered_analysis_includes_cuped():
    experiment_id = client.post(API, json=_payload(config={})).json()["id"]
    client.post(f"{API}/{experiment_id}/preregister")
    result = _analyze(experiment_id, generate_experiment(n_users=2000, seed=3))["body"]
    assert result["analysis"]["cuped"]["n"] == 2000
