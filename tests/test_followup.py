"""The follow-up list: fixed duties, calls ordered by the score, decisions made by people."""

import inspect
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.api.main import app
from src.followup import found_by_calls, order_calls, required_steps

client = TestClient(app)
AUTH = {"X-API-Key": "dev-key-klinik_a"}
CALM = {
    "patient_id": "A-1",
    "age": 41,
    "gender": "female",
    "num_conditions": 2,
    "num_medications": 4,
    "recent_encounters": 0,
    "discharge_medications": 1,
    "complex_need": False,
    "home_care": False,
}
FREQUENT = {
    **CALM,
    "patient_id": "A-2",
    "age": 78,
    "num_conditions": 9,
    "num_medications": 22,
    "recent_encounters": 6,
}


def ids(steps):
    return [s.id for s in steps]


# The website runs the same rules in JavaScript and is tested with a copy of this file.
CASES = json.loads((Path(__file__).parent / "followup_cases.json").read_text(encoding="utf-8"))


def test_the_score_cannot_influence_the_required_steps():
    assert list(inspect.signature(required_steps).parameters) == [
        "discharge_medications",
        "complex_need",
        "home_care",
    ]


def test_a_decision_about_the_call_is_recorded_too():
    body = {"patient_id": "A-10", "step": "call", "decision": "not_needed", "reason": "Daughter"}
    answer = client.post("/api/v1/followup/decisions", json=body, headers=AUTH)
    assert answer.status_code == 201 and answer.json()["reason"] == "Daughter"


@pytest.mark.parametrize("facts, expected", CASES["steps"])
def test_required_steps(facts, expected):
    assert ids(required_steps(*facts)) == expected


@pytest.mark.parametrize("given, expected", CASES["calls"])
def test_calls_go_to_the_highest_scores_until_the_capacity_is_used(given, expected):
    assert [list(row) for row in order_calls(*given)] == expected


def test_found_by_calls():
    assert found_by_calls([1, 0, 1, 0], [0.9, 0.8, 0.1, 0.2], 0.25) == 0.5
    assert found_by_calls([1, 0, 1, 0], [0.9, 0.8, 0.1, 0.2], 1.0) == 1.0


def test_list_orders_calls_but_never_removes_a_required_step():
    body = {"capacity": 1, "patients": [{**CALM, "discharge_medications": 5}, FREQUENT]}
    result = client.post("/api/v1/followup", json=body, headers=AUTH).json()["patients"]
    assert [p["patient_id"] for p in result] == ["A-2", "A-1"]
    assert [p["call"] for p in result] == [True, False]
    # the patient without a call still keeps the medication plan
    assert [s["id"] for s in result[1]["steps"]] == ["plan", "letter", "medication_plan"]


def test_list_refuses_duplicates_empty_lists_and_strangers():
    twice = {"capacity": 1, "patients": [CALM, CALM]}
    assert client.post("/api/v1/followup", json=twice, headers=AUTH).status_code == 422
    empty = {"capacity": 1, "patients": []}
    assert client.post("/api/v1/followup", json=empty, headers=AUTH).status_code == 422
    assert client.post("/api/v1/followup", json=twice).status_code == 403


def test_a_person_decides_and_the_decision_is_kept():
    done = {"patient_id": "A-9", "step": "letter", "decision": "done"}
    assert client.post("/api/v1/followup/decisions", json=done, headers=AUTH).status_code == 201
    skip = {"patient_id": "A-9", "step": "appointment", "decision": "not_needed"}
    answer = client.post("/api/v1/followup/decisions", json=skip, headers=AUTH)
    assert answer.status_code == 422 and "reason" in answer.json()["detail"]
    skip["reason"] = "Appointment already exists"
    assert client.post("/api/v1/followup/decisions", json=skip, headers=AUTH).status_code == 201
    kept = client.get("/api/v1/followup/decisions?patient_id=A-9", headers=AUTH).json()
    assert [(d["step"], d["decision"]) for d in kept] == [
        ("letter", "done"),
        ("appointment", "not_needed"),
    ]
    assert all(d["decided_by"].startswith("api-key:") for d in kept)


def test_unknown_step_is_refused():
    body = {"patient_id": "A-9", "step": "surgery", "decision": "done"}
    assert client.post("/api/v1/followup/decisions", json=body, headers=AUTH).status_code == 422
