"""Lifecycle, pre-registration integrity, and error-handling tests for the API."""

import io

from fastapi.testclient import TestClient

from app.main import app
from experimentiq.simulation.generator import generate_experiment

client = TestClient(app, raise_server_exceptions=False)


def _csv(frame) -> tuple[str, io.BytesIO, str]:
    return ("data.csv", io.BytesIO(frame.to_csv(index=False).encode()), "text/csv")


def _create(**overrides) -> int:
    payload = {
        "name": "lifecycle",
        "planned_sample_size": 2000,
        "minimum_practical_effect": 0.01,
        **overrides,
    }
    response = client.post("/api/v1/experiments", json=payload)
    assert response.status_code == 200, response.text
    return response.json()["id"]


def test_demo_is_preregistered_and_ships_on_powered_data():
    demo = client.post("/api/v1/demo/seed").json()
    experiment_id = demo["experiment_id"]
    detail = client.get(f"/api/v1/experiments/{experiment_id}").json()
    assert detail["status"] == "RUNNING"
    assert detail["preregistration_hash"]
    assert "path" not in demo  # no server-side file paths in responses
    assert len(demo["sha256"]) == 64

    analyzed = client.post(f"/api/v1/experiments/{experiment_id}/analyze").json()
    assert analyzed["decision"]["label"] == "SHIP"
    assert analyzed["analysis"]["guardrails"][0]["metric"] == "session_count"
    assert len(analyzed["report"]["reproducibility"]["data_version"]) == 64

    listed = client.get("/api/v1/experiments").json()
    assert any(row["id"] == experiment_id and row["latest_run_id"] for row in listed)


def test_preregistration_is_frozen_and_one_time():
    experiment_id = _create()
    assert client.post(f"/api/v1/experiments/{experiment_id}/preregister").status_code == 200
    again = client.post(f"/api/v1/experiments/{experiment_id}/preregister")
    assert again.status_code == 409

    frame = generate_experiment(n_users=2000, seed=1, absolute_effect=0.03, scenario="positive")
    client.post(f"/api/v1/experiments/{experiment_id}/upload", files={"file": _csv(frame)})
    client.post(f"/api/v1/experiments/{experiment_id}/analyze")
    after_analysis = client.post(f"/api/v1/experiments/{experiment_id}/preregister")
    assert after_analysis.status_code == 409
    assert client.get(f"/api/v1/experiments/{experiment_id}").json()["status"] in {
        "COMPLETED",
        "INVALIDATED",
    }


def test_preregistration_requires_plan_and_threshold_and_no_data():
    no_threshold = _create(minimum_practical_effect=None)
    assert client.post(f"/api/v1/experiments/{no_threshold}/preregister").status_code == 400
    no_plan = _create(planned_sample_size=0)
    assert client.post(f"/api/v1/experiments/{no_plan}/preregister").status_code == 400

    with_data = _create()
    frame = generate_experiment(n_users=200, seed=2)
    client.post(f"/api/v1/experiments/{with_data}/upload", files={"file": _csv(frame)})
    assert client.post(f"/api/v1/experiments/{with_data}/preregister").status_code == 409


def test_unregistered_analysis_is_exploratory():
    experiment_id = _create(planned_sample_size=13380)
    frame = generate_experiment(n_users=13380, seed=42, absolute_effect=0.025, scenario="positive")
    client.post(f"/api/v1/experiments/{experiment_id}/upload", files={"file": _csv(frame)})
    result = client.post(f"/api/v1/experiments/{experiment_id}/analyze").json()
    assert result["decision"]["label"] == "INCONCLUSIVE"
    assert "NOT_PREREGISTERED" in result["decision"]["reason_codes"]


def test_planned_unequal_allocation_is_used_for_srm():
    experiment_id = _create(expected_allocation={"control": 0.3, "treatment": 0.7})
    frame = generate_experiment(n_users=4000, seed=3, allocation=0.7)
    client.post(f"/api/v1/experiments/{experiment_id}/upload", files={"file": _csv(frame)})
    quality = client.post(f"/api/v1/experiments/{experiment_id}/validate").json()
    assert "sample_ratio_mismatch" not in quality["blocking_checks"]


def test_label_mismatch_and_single_variant_are_client_visible_failures():
    mismatch = _create()
    frame = generate_experiment(n_users=300, seed=3)
    frame["variant"] = frame["variant"].str.capitalize()
    client.post(f"/api/v1/experiments/{mismatch}/upload", files={"file": _csv(frame)})
    quality = client.post(f"/api/v1/experiments/{mismatch}/validate")
    assert quality.status_code == 200
    assert "unexpected_variants" in quality.json()["blocking_checks"]

    single = _create()
    frame = generate_experiment(n_users=300, seed=3)
    frame["variant"] = "control"
    client.post(f"/api/v1/experiments/{single}/upload", files={"file": _csv(frame)})
    analyzed = client.post(f"/api/v1/experiments/{single}/analyze")
    assert analyzed.status_code == 200
    assert analyzed.json()["decision"]["label"] == "INVALID_EXPERIMENT"


def test_uploads_are_content_addressed_and_never_overwrite():
    experiment_id = _create()
    first = client.post(
        f"/api/v1/experiments/{experiment_id}/upload",
        files={"file": _csv(generate_experiment(n_users=100, seed=1))},
    ).json()
    second = client.post(
        f"/api/v1/experiments/{experiment_id}/upload",
        files={"file": _csv(generate_experiment(n_users=100, seed=2))},
    ).json()
    assert first["sha256"] != second["sha256"]


def test_invalid_inputs_return_4xx_not_500():
    assert (
        client.post(
            "/api/v1/design/sample-size", json={"baseline_rate": 1.5, "mde_absolute": 0.02}
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/v1/design/sample-size", json={"metric_type": "continuous", "mde_absolute": 1}
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/v1/analysis/decision",
            json={
                "quality": {},
                "frequentist": {},
                "observed_sample_size": 1,
                "policy": {"foo": 1},
            },
        ).status_code
        == 422
    )
    assert (
        client.post("/api/v1/analysis/cuped", json={"records": [{"a": 1}] * 5}).status_code == 400
    )
    assert client.post("/api/v1/simulation/run", json={"mode": "full"}).status_code == 403
    assert client.post("/api/v1/simulation/run", json={"mode": "banana"}).status_code == 422
    bad_file = client.post(
        f"/api/v1/experiments/{_create()}/upload",
        files={"file": ("x.parquet", io.BytesIO(b"not parquet"), "application/octet-stream")},
    )
    assert bad_file.status_code == 400


def test_report_format_is_validated_and_downloadable():
    experiment_id = client.post("/api/v1/demo/seed").json()["experiment_id"]
    client.post(f"/api/v1/experiments/{experiment_id}/analyze")
    assert client.get(f"/api/v1/experiments/{experiment_id}/report?fmt=xml").status_code == 422
    pdf = client.get(f"/api/v1/experiments/{experiment_id}/report?fmt=pdf")
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert "attachment" in pdf.headers["content-disposition"]


def test_sequential_endpoint_reports_harm():
    response = client.post(
        "/api/v1/analysis/sequential",
        json={
            "planned_n_total": 8000,
            "looks": [
                {
                    "n_control": 2000,
                    "n_treatment": 2000,
                    "conversions_control": 300,
                    "conversions_treatment": 200,
                }
            ],
        },
    )
    assert response.status_code == 200
    assert response.json()["decision"] == "STOP_HARM"


def test_simulation_runs_as_background_job(monkeypatch):
    from app.api import routes

    monkeypatch.setattr(routes, "run_validation", lambda mode, seed: {"mode": mode, "seed": seed})
    started = client.post("/api/v1/simulation/run", json={"mode": "quick", "seed": 7})
    assert started.status_code == 202
    job = client.get(f"/api/v1/jobs/{started.json()['job_id']}").json()
    assert job["status"] == "completed"
    assert job["result"] == {"mode": "quick", "seed": 7}


def test_preregistered_alternative_is_frozen_and_used():
    """Regression: a one-sided plan was frozen without its direction and analysed two-sided."""
    experiment_id = _create(
        planned_sample_size=4000, config={"alternative": "greater", "monthly_users": 1000}
    )
    record = client.post(f"/api/v1/experiments/{experiment_id}/preregister").json()
    assert record["decision_criteria"]["frozen_config"]["alternative"] == "greater"
    frame = generate_experiment(n_users=4000, seed=2, absolute_effect=0.03, scenario="positive")
    client.post(f"/api/v1/experiments/{experiment_id}/upload", files={"file": _csv(frame)})
    analyzed = client.post(f"/api/v1/experiments/{experiment_id}/analyze").json()
    assert analyzed["analysis"]["frequentist"]["alternative"] == "greater"
    assert analyzed["analysis"]["methodology"]["alternative"] == "greater"


def test_one_sided_test_against_the_direction_is_rejected():
    payload = {"name": "wrong way", "planned_sample_size": 4000, "minimum_practical_effect": 0.01}
    response = client.post(
        "/api/v1/experiments", json={**payload, "config": {"alternative": "less"}}
    )
    assert response.status_code == 422
    assert "contradicts higher_is_better" in response.text
    design = client.post(
        "/api/v1/design/sample-size",
        json={
            "baseline_rate": 0.1,
            "mde_absolute": 0.01,
            "alternative": "greater",
            "higher_is_better": False,
        },
    )
    assert design.status_code == 400


def test_lower_is_better_experiment_ships_a_reduction():
    """A churn-style metric: the treatment lowers the rate and should ship."""
    design = client.post(
        "/api/v1/design/sample-size",
        json={
            "baseline_rate": 0.13,
            "mde_absolute": 0.015,
            "higher_is_better": False,
            "alternative": "less",
        },
    ).json()
    assert design["higher_is_better"] is False
    assert design["power_curve"][-1]["mde_absolute"] < 0 < design["power_curve"][-1]["improvement"]
    assert design["power_curve"][-1]["power"] > 0.9

    experiment_id = _create(
        planned_sample_size=design["n_total"],
        minimum_practical_effect=0.005,
        higher_is_better=False,
        config={"alternative": "less"},
    )
    assert client.post(f"/api/v1/experiments/{experiment_id}/preregister").status_code == 200
    frame = generate_experiment(
        n_users=design["n_total"], seed=8, scenario="positive", absolute_effect=0.03, baseline=0.10
    )
    # Relabel so that the treatment has the lower rate.
    frame["variant"] = frame["variant"].map({"control": "treatment", "treatment": "control"})
    client.post(f"/api/v1/experiments/{experiment_id}/upload", files={"file": _csv(frame)})
    result = client.post(f"/api/v1/experiments/{experiment_id}/analyze").json()
    assert result["analysis"]["frequentist"]["estimate"] < 0
    assert result["analysis"]["methodology"]["higher_is_better"] is False
    assert result["analysis"]["bayesian"]["probability_of_superiority"] > 0.99
    assert result["decision"]["label"] == "SHIP"


def test_one_sided_power_curve_matches_the_one_sided_design():
    response = client.post(
        "/api/v1/design/sample-size",
        json={
            "metric_type": "binary",
            "baseline_rate": 0.1,
            "mde_absolute": 0.02,
            "alternative": "greater",
        },
    )
    body = response.json()
    at_mde = next(row for row in body["power_curve"] if abs(row["mde_absolute"] - 0.02) < 1e-9)
    assert abs(at_mde["power"] - 0.8) < 0.01
    assert body["n_total"] == body["n_control"] + body["n_treatment"]


def test_analysis_without_traffic_has_no_invented_projection():
    experiment_id = _create(planned_sample_size=2000)
    frame = generate_experiment(n_users=2000, seed=4, absolute_effect=0.03, scenario="positive")
    client.post(f"/api/v1/experiments/{experiment_id}/upload", files={"file": _csv(frame)})
    analyzed = client.post(f"/api/v1/experiments/{experiment_id}/analyze").json()
    assert analyzed["impact"] is None
