"""Inputs the dashboard can send that must be refused, with a message that helps."""

import io

import pytest
from fastapi.testclient import TestClient

from app.api import routes
from app.main import app
from experimentiq.simulation.generator import generate_experiment

client = TestClient(app, raise_server_exceptions=False)
API = "/api/v1"
PLAN = {"name": "inputs", "planned_sample_size": 2000, "minimum_practical_effect": 0.01}


def _with_data(columns: dict[str, str]) -> str:
    created = client.post(f"{API}/experiments", json=PLAN)
    base = f"{API}/experiments/{created.json()['id']}"
    frame = generate_experiment(n_users=200, seed=4).rename(columns=columns)
    body = io.BytesIO(frame.to_csv(index=False).encode())
    uploaded = client.post(f"{base}/upload", files={"file": ("d.csv", body, "text/csv")})
    assert uploaded.status_code == 200, uploaded.text
    return base


def _stored_mapping(base: str) -> dict[str, str]:
    return client.get(base).json()["datasets"][-1]["mapping"]


# --- Plan ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["", "   ", "\t\n"])
def test_blank_name_is_rejected(name):
    assert client.post(f"{API}/experiments", json={**PLAN, "name": name}).status_code == 422


def test_name_is_stored_without_surrounding_spaces():
    created = client.post(f"{API}/experiments", json={**PLAN, "name": "  checkout  "})
    assert created.json()["name"] == "checkout"


def test_minimum_practical_effect_cannot_be_negative():
    refused = client.post(f"{API}/experiments", json={**PLAN, "minimum_practical_effect": -0.01})
    assert refused.status_code == 422
    zero = client.post(f"{API}/experiments", json={**PLAN, "minimum_practical_effect": 0})
    assert zero.status_code == 200


# --- Mapping ------------------------------------------------------------------------


def test_mapping_without_a_required_column_is_not_stored():
    base = _with_data({"user_id": "uid", "variant": "bucket"})
    before = _stored_mapping(base)
    refused = client.post(f"{base}/map", json={"mapping": {"user_id": "uid", "variant": ""}})
    assert refused.status_code == 400
    assert "variant" in refused.json()["detail"]
    assert _stored_mapping(base) == before

    accepted = client.post(f"{base}/map", json={"mapping": {"user_id": "uid", "variant": "bucket"}})
    assert accepted.status_code == 200
    assert client.post(f"{base}/validate").status_code == 200


def test_one_column_cannot_fill_two_roles():
    base = _with_data({})
    mapping = {"user_id": "user_id", "variant": "variant"}
    twice = {**mapping, "revenue": "revenue", "ratio_numerator": "revenue"}
    refused = client.post(f"{base}/map", json={"mapping": twice})
    assert refused.status_code == 400
    assert refused.json()["detail"] == (
        "Column 'revenue' is mapped more than once: revenue, ratio_numerator"
    )


def test_required_columns_with_their_own_name_need_no_mapping():
    base = _with_data({})
    assert client.post(f"{base}/map", json={"mapping": {"user_id": ""}}).status_code == 200


# --- Messages -----------------------------------------------------------------------


def test_broken_parquet_message_does_not_show_the_server_path():
    created = client.post(f"{API}/experiments", json=PLAN)
    response = client.post(
        f"{API}/experiments/{created.json()['id']}/upload",
        files={"file": ("bad.parquet", io.BytesIO(b"nope"), "application/octet-stream")},
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "Could not parse bad.parquet: not a valid Parquet file"


def test_settings_report_the_configuration_without_credentials(monkeypatch):
    url = "postgresql+psycopg://user:secret@db:5432/experimentiq"
    monkeypatch.setattr(routes.settings, "database_url", url)
    monkeypatch.setattr(routes.settings, "random_seed", 7)
    response = client.get(f"{API}/settings")
    assert response.json()["database"] == "postgresql"
    assert response.json()["random_seed"] == 7
    assert "secret" not in response.text


@pytest.mark.parametrize(
    ("content", "problem"),
    [
        (b"user_id;variant;converted\nu1;control;0\n", "separated by commas"),
        (b"user_id,variant,converted\n", "has no rows"),
    ],
)
def test_file_without_usable_data_is_refused_and_not_kept(content, problem):
    created = client.post(f"{API}/experiments", json=PLAN)
    base = f"{API}/experiments/{created.json()['id']}"
    response = client.post(
        f"{base}/upload", files={"file": ("d.csv", io.BytesIO(content), "text/csv")}
    )
    assert response.status_code == 400
    assert problem in response.json()["detail"]
    detail = client.get(base).json()
    assert detail["datasets"] == [] and detail["status"] == "DRAFT"
