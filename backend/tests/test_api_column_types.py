"""Uploads with 0/1 variant codes and text outcomes."""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app, raise_server_exceptions=False)


def _upload(rows: list[str], header: str, mapping: dict[str, str], **plan) -> int:
    experiment_id = client.post("/api/v1/experiments", json={"name": "types", **plan}).json()["id"]
    csv = "\n".join([header, *rows]).encode()
    base = f"/api/v1/experiments/{experiment_id}"
    assert client.post(f"{base}/upload", files={"file": ("d.csv", csv, "text/csv")}).is_success
    assert client.post(f"{base}/map", json={"mapping": mapping}).is_success
    return experiment_id


def test_zero_one_variant_column_is_analysed():
    rows = [f"{i},{i % 2},{int(i % 10 < 3 + i % 2)}" for i in range(400)]
    experiment_id = _upload(
        rows,
        "id,treat,outcome",
        {"user_id": "id", "variant": "treat"},
        primary_metric="outcome",
        control_label="0",
        treatment_label="1",
    )
    response = client.post(f"/api/v1/experiments/{experiment_id}/analyze")
    assert response.status_code == 200
    descriptives = response.json()["analysis"]["descriptives"]
    assert (descriptives["n_control"], descriptives["n_treatment"]) == (200, 200)


def test_text_outcome_is_a_client_error_with_an_explanation():
    rows = [f"{i},{'control' if i % 2 else 'treatment'},no event" for i in range(40)]
    experiment_id = _upload(
        rows,
        "id,group,outcome",
        {"user_id": "id", "variant": "group"},
        primary_metric="outcome",
    )
    response = client.post(f"/api/v1/experiments/{experiment_id}/analyze")
    assert response.status_code == 400
    assert "found text such as 'no event'" in response.json()["detail"]
