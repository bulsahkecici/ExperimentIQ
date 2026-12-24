"""A/B/n experiments through the API."""

import io

import numpy as np
from fastapi.testclient import TestClient

from app.main import app
from experimentiq.simulation.generator import generate_experiment

client = TestClient(app, raise_server_exceptions=False)
API = "/api/v1"


def _three_arm_csv(n_users: int, seed: int, effect_b: float) -> tuple[str, io.BytesIO, str]:
    frame = generate_experiment(n_users=n_users, seed=seed, scenario="aa", n_variants=3)
    frame["variant"] = frame["variant"].map(
        {"control": "control", "treatment": "a", "treatment2": "b"}
    )
    rng = np.random.default_rng(seed)
    is_b = frame["variant"] == "b"
    frame.loc[is_b, "converted"] = rng.binomial(1, 0.10 + effect_b, int(is_b.sum()))
    return ("abn.csv", io.BytesIO(frame.to_csv(index=False).encode()), "text/csv")


def test_abn_experiment_is_designed_frozen_and_analysed_per_arm():
    design = client.post(
        f"{API}/design/sample-size",
        json={"baseline_rate": 0.10, "mde_absolute": 0.03, "n_variants": 3},
    ).json()
    assert design["alpha_per_comparison"] == 0.025
    created = client.post(
        f"{API}/experiments",
        json={
            "name": "abn",
            "planned_sample_size": design["n_total"],
            "minimum_practical_effect": 0.01,
            "treatment_labels": ["a", "b"],
        },
    )
    assert created.status_code == 200, created.text
    experiment_id = created.json()["id"]
    detail = client.get(f"{API}/experiments/{experiment_id}").json()
    assert detail["config"]["treatment_labels"] == ["a", "b"]
    assert detail["config"]["expected_allocation"] == {"control": 1 / 3, "a": 1 / 3, "b": 1 / 3}
    frozen = client.post(f"{API}/experiments/{experiment_id}/preregister").json()
    assert frozen["decision_criteria"]["frozen_config"]["treatment_labels"] == ["a", "b"]

    upload = client.post(
        f"{API}/experiments/{experiment_id}/upload",
        files={"file": _three_arm_csv(design["n_total"], seed=41, effect_b=0.05)},
    )
    assert upload.status_code == 200
    result = client.post(f"{API}/experiments/{experiment_id}/analyze").json()
    assert result["decision"]["label"] == "SHIP"
    assert result["decision"]["arm"] == "b"
    assert [row["arm"] for row in result["analysis"]["arms"]] == ["a", "b"]
    assert result["analysis"]["multiple_testing"]["family_size"] == 2


def test_abn_design_validation():
    base = {"name": "abn", "planned_sample_size": 3000, "minimum_practical_effect": 0.01}
    same = client.post(f"{API}/experiments", json={**base, "treatment_labels": ["control", "b"]})
    assert same.status_code == 422
    missing = client.post(
        f"{API}/experiments",
        json={
            **base,
            "treatment_labels": ["a", "b"],
            "expected_allocation": {"control": 0.5, "a": 0.5},
        },
    )
    assert missing.status_code == 422
    from_allocation = client.post(
        f"{API}/experiments",
        json={**base, "expected_allocation": {"control": 0.5, "x": 0.25, "y": 0.25}},
    )
    assert from_allocation.status_code == 200
    detail = client.get(f"{API}/experiments/{from_allocation.json()['id']}").json()
    assert detail["config"]["treatment_labels"] == ["x", "y"]
