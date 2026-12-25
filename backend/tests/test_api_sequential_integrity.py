"""BUG-006: looks are cumulative, scheduled, immutable, and end when the plan says so."""

import io
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app, raise_server_exceptions=False)
API = "/api/v1/experiments"
SEQUENTIAL = {"config": {"stopping_rule": "obrien_fleming"}}


def _create(preregister: bool = True, **overrides) -> int:
    payload = {"name": "x", "planned_sample_size": 4000, "minimum_practical_effect": 0.001}
    response = client.post(API, json={**payload, **overrides})
    assert response.status_code == 200, response.text
    experiment_id = response.json()["id"]
    if preregister:
        assert client.post(f"{API}/{experiment_id}/preregister").status_code == 200
    return experiment_id


def _frame(x_c: int, n_c: int, x_t: int, n_t: int, prefix: str = "") -> pd.DataFrame:
    """Users are numbered, so a larger frame contains the users of a smaller one."""
    return pd.DataFrame(
        {
            "user_id": [f"{prefix}c{i}" for i in range(n_c)]
            + [f"{prefix}t{i}" for i in range(n_t)],
            "variant": ["control"] * n_c + ["treatment"] * n_t,
            "converted": [1] * x_c + [0] * (n_c - x_c) + [1] * x_t + [0] * (n_t - x_t),
        }
    )


def _upload(experiment_id: int, frame: pd.DataFrame):
    content = io.BytesIO(frame.to_csv(index=False).encode())
    return client.post(
        f"{API}/{experiment_id}/upload", files={"file": ("d.csv", content, "text/csv")}
    )


def _look(experiment_id: int, frame: pd.DataFrame):
    assert _upload(experiment_id, frame).status_code == 200
    return client.post(f"{API}/{experiment_id}/analyze")


def _status(experiment_id: int) -> str:
    return client.get(f"{API}/{experiment_id}").json()["status"]


FIRST = _frame(100, 1000, 110, 1000)


@pytest.mark.parametrize(
    ("second", "message"),
    [
        (_frame(100, 1000, 190, 1000), "same number of users"),
        (_frame(150, 1500, 260, 1500, prefix="new-"), "missing"),
        (_frame(100, 990, 180, 1500), "cumulative"),
        (_frame(60, 1500, 260, 1500), "conversions"),
        (
            _frame(150, 1500, 260, 1500).replace({"user_id": {"c5": "t5", "t5": "c5"}}),
            "changed arm",
        ),
    ],
    ids=["same size", "other users", "arm shrinks", "conversions fall", "arms swapped"],
)
def test_a_look_must_contain_the_earlier_look(second, message):
    experiment_id = _create(**SEQUENTIAL)
    assert _look(experiment_id, FIRST).json()["decision"]["label"] == "CONTINUE_EXPERIMENT"
    response = _look(experiment_id, second)
    assert response.status_code == 400, response.text
    assert message in response.json()["detail"]
    # The rejected data left no look behind, and valid data can still follow.
    valid = _look(experiment_id, _frame(150, 1500, 170, 1500)).json()
    assert len(valid["analysis"]["sequential"]["interim_looks"]) == 2


def test_a_late_conversion_is_not_an_inconsistency():
    experiment_id = _create(**SEQUENTIAL)
    _look(experiment_id, FIRST)
    later = _frame(160, 1500, 175, 1500)  # users 100 to 159 converted after the first look
    assert _look(experiment_id, later).status_code == 200


def test_same_data_repeats_the_look():
    experiment_id = _create(**SEQUENTIAL)
    first = _look(experiment_id, FIRST).json()
    assert first["analysis_role"] == "interim"
    again = _look(experiment_id, FIRST).json()
    assert again["analysis_role"] == "reanalysis"
    assert again["decision"] == first["decision"]
    assert len(again["analysis"]["sequential"]["interim_looks"]) == 1


def test_a_stopped_experiment_takes_no_further_look():
    experiment_id = _create(**SEQUENTIAL)
    stopped = _look(experiment_id, _frame(100, 1000, 200, 1000)).json()
    assert stopped["decision"]["label"] == "SHIP"
    assert stopped["analysis"]["sequential"]["decision"] == "STOP_EFFICACY"

    later = _look(experiment_id, _frame(150, 1500, 210, 1500))
    assert later.status_code == 409
    assert "concluded" in later.json()["detail"]
    assert _status(experiment_id) == "COMPLETED"
    kept = client.get(f"{API}/{experiment_id}/results").json()
    assert kept["decision"]["label"] == "SHIP"
    # Estimate, interval and stop belong to the same look.
    sequential = kept["analysis"]["sequential"]
    assert sequential["stop_look"] == len(sequential["interim_looks"]) == 1
    look = sequential["interim_looks"][-1]
    assert look["estimate"] == pytest.approx(kept["analysis"]["frequentist"]["estimate"])
    assert kept["analysis"]["frequentist"]["n_treatment"] == 1000


def test_validating_new_data_cannot_reopen_or_invalidate_a_concluded_experiment():
    experiment_id = _create(**SEQUENTIAL)
    _look(experiment_id, _frame(100, 1000, 200, 1000))
    _upload(experiment_id, _frame(5, 100, 5, 900))  # a broken split
    client.post(f"{API}/{experiment_id}/validate")
    assert _status(experiment_id) == "COMPLETED"


def test_reanalysis_is_labelled_and_reproduces_the_decision():
    experiment_id = _create(**SEQUENTIAL)
    data = _frame(100, 1000, 200, 1000)
    original = _look(experiment_id, data).json()
    assert original["analysis_role"] == "confirmatory"
    repeated = _look(experiment_id, data).json()
    assert repeated["analysis_role"] == "reanalysis"
    assert repeated["decision"] == original["decision"]


def test_analysed_columns_cannot_be_remapped():
    frame = _frame(200, 2000, 205, 2000)
    frame["other"] = _frame(200, 2000, 400, 2000)["converted"]
    experiment_id = _create()
    assert _look(experiment_id, frame).json()["decision"]["label"] == "INCONCLUSIVE"
    mapping = {"user_id": "user_id", "variant": "variant", "converted": "other"}
    response = client.post(f"{API}/{experiment_id}/map", json={"mapping": mapping})
    assert response.status_code == 409
    # Uploading the same file again does not get around it.
    _upload(experiment_id, frame)
    assert client.post(f"{API}/{experiment_id}/map", json={"mapping": mapping}).status_code == 409


def test_look_schedule_is_frozen_and_enforced():
    config = {"stopping_rule": "obrien_fleming", "information_fractions": [0.5, 1.0]}
    experiment_id = _create(config=config)
    detail = client.get(f"{API}/{experiment_id}").json()
    assert detail["config"]["information_fractions"] == [0.5, 1.0]

    early = _look(experiment_id, _frame(50, 500, 55, 500))
    assert early.status_code == 400
    assert "2,000 users" in early.json()["detail"]
    assert "frequentist" not in early.text  # nothing about the effect is revealed

    assert _look(experiment_id, FIRST).status_code == 200
    unplanned = _look(experiment_id, _frame(150, 1500, 170, 1500))
    assert unplanned.status_code == 400
    final = _look(experiment_id, _frame(200, 2010, 215, 2010)).json()
    assert final["analysis"]["sequential"]["decision"] == "FINAL_NO_CROSSING"


def test_schedule_is_part_of_the_preregistration():
    hashes = set()
    for fractions in ([0.5, 1.0], [0.25, 1.0]):
        config = {"stopping_rule": "obrien_fleming", "information_fractions": fractions}
        experiment_id = _create(preregister=False, config=config)
        record = client.post(f"{API}/{experiment_id}/preregister").json()
        frozen = record["decision_criteria"]["frozen_config"]
        assert frozen["information_fractions"] == fractions
        hashes.add(record["config_hash"])
    assert len(hashes) == 2


@pytest.mark.parametrize(
    "config",
    [
        {"stopping_rule": "obrien_fleming", "information_fractions": [0.5, 0.4, 1.0]},
        {"stopping_rule": "obrien_fleming", "information_fractions": [0.5]},
        {"stopping_rule": "obrien_fleming", "information_fractions": [0, 1.0]},
        {"stopping_rule": "obrien_fleming", "information_fractions": "half"},
        {"information_fractions": [0.5, 1.0]},
    ],
)
def test_invalid_schedules_are_rejected(config):
    payload = {"name": "x", "planned_sample_size": 4000, "config": config}
    assert client.post(API, json=payload).status_code == 400


def test_fixed_horizon_sample_cannot_grow_after_the_result():
    experiment_id = _create()
    assert _look(experiment_id, _frame(200, 2000, 230, 2000)).json()["decision"]["label"] == (
        "INCONCLUSIVE"
    )
    grown = _look(experiment_id, _frame(300, 3000, 380, 3000))
    assert grown.status_code == 409
    assert _status(experiment_id) == "COMPLETED"


def test_fixed_horizon_overrun_after_interim_results_cannot_ship():
    experiment_id = _create()
    assert _look(experiment_id, _frame(190, 1900, 220, 1900)).json()["decision"]["label"] == (
        "CONTINUE_EXPERIMENT"
    )
    grown = _look(experiment_id, _frame(300, 3000, 420, 3000)).json()
    assert grown["decision"]["label"] == "INCONCLUSIVE"
    assert "SAMPLE_GREW_AFTER_INTERIM_RESULTS" in grown["decision"]["reason_codes"]

    # Without an earlier result the same overrun says nothing about the outcome.
    unseen = _create()
    assert _look(unseen, _frame(300, 3000, 420, 3000)).json()["decision"]["label"] == "SHIP"


def test_exploratory_experiments_stay_open():
    experiment_id = _create(preregister=False)
    assert _look(experiment_id, _frame(200, 2000, 230, 2000)).status_code == 200
    second = _look(experiment_id, _frame(300, 3000, 380, 3000))
    assert second.status_code == 200
    assert second.json()["analysis_role"] == "exploratory"
    assert second.json()["decision"]["label"] != "SHIP"


def test_invalid_data_can_be_corrected():
    experiment_id = _create()
    broken = _frame(200, 2000, 260, 2000).replace({"variant": {"treatment": "Treatment"}})
    assert _look(experiment_id, broken).json()["decision"]["label"] == "INVALID_EXPERIMENT"
    assert _look(experiment_id, _frame(200, 2000, 300, 2000)).json()["decision"]["label"] == "SHIP"


def test_a_changed_dataset_file_is_detected():
    from app.database.session import SessionLocal
    from app.models.entities import Dataset

    experiment_id = _create(**SEQUENTIAL)
    _look(experiment_id, FIRST)
    with SessionLocal() as db:
        path = db.query(Dataset).filter(Dataset.experiment_id == experiment_id).one().path
    _frame(100, 1000, 300, 1000).to_csv(path, index=False)
    assert client.post(f"{API}/{experiment_id}/analyze").status_code == 409
    # The next look cannot be compared with an earlier one that is damaged or gone.
    assert _look(experiment_id, _frame(150, 1500, 170, 1500)).status_code == 409
    Path(path).unlink()
    assert _look(experiment_id, _frame(150, 1500, 170, 1500)).status_code == 409


def test_datasets_from_before_hashing_can_still_be_analysed():
    from app.database.session import SessionLocal
    from app.models.entities import Dataset

    experiment_id = _create(preregister=False)
    _upload(experiment_id, FIRST)
    with SessionLocal() as db:
        db.query(Dataset).filter(Dataset.experiment_id == experiment_id).one().version = "v1"
        db.commit()
    assert client.post(f"{API}/{experiment_id}/analyze").status_code == 200


def test_a_changed_preregistration_is_detected():
    from app.database.session import SessionLocal
    from app.models.entities import PreRegistrationRecord

    experiment_id = _create()
    with SessionLocal() as db:
        record = (
            db.query(PreRegistrationRecord)
            .filter(PreRegistrationRecord.experiment_id == experiment_id)
            .one()
        )
        payload = dict(record.payload)
        frozen = {**payload["decision_criteria"]["frozen_config"], "alpha": 0.2}
        record.payload = {**payload, "decision_criteria": {"frozen_config": frozen}}
        db.commit()
    response = _look(experiment_id, _frame(200, 2000, 300, 2000))
    assert response.status_code == 409
    assert "pre-registration" in response.json()["detail"]


def test_a_plan_that_can_never_ship_is_rejected_at_design_time():
    payload = {
        "name": "x",
        "planned_sample_size": 4000,
        "metric_type": "ratio",
        "config": {"max_expected_loss": 0.01},
    }
    response = client.post(API, json=payload)
    assert response.status_code == 400
    assert "max_expected_loss" in response.json()["detail"]
