from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

import src.api.main as api
from src.api.main import app
from src.db import Prediction, User, session_scope
from src.models import RiskModel

client = TestClient(app)


class _ConstantEstimator:
    """Stand-in model that always returns the same probability."""

    def __init__(self, probability):
        self.probability = probability

    def predict_proba(self, frame):
        return [[1.0 - self.probability, self.probability]] * len(frame)

    def predict(self, frame):
        return [int(self.probability >= 0.5)] * len(frame)


@pytest.fixture
def constant_model():
    """Swap the served model for one with a known output, then restore the real one."""
    original = api._risk_model

    def install(probability, version="test-model"):
        api.set_risk_model(
            RiskModel(
                estimator=_ConstantEstimator(probability),
                version=version,
                source="test",
            )
        )

    yield install
    api.set_risk_model(original)


AUTH = {"X-API-Key": "dev-key-klinik_a"}
BASE = {
    "patient_id": "TEST001",
    "age": 65,
    "gender": "male",
    "recent_encounters": 3,
    "conditions": ["diabetes", "hypertension"],
    "medications": ["metformin", "lisinopril"],
}


def test_read_root():
    assert client.get("/").status_code == 200


def test_health_check():
    r = client.get("/health").json()
    assert r["status"] == "healthy"
    assert "version" in r


def test_predict_missing_api_key_returns_403():
    assert client.post("/api/v1/predict", json=BASE).status_code == 403


def test_predict_wrong_api_key_returns_403():
    assert (
        client.post("/api/v1/predict", json=BASE, headers={"X-API-Key": "bad"}).status_code == 403
    )


def test_institutions_missing_api_key_returns_403():
    assert client.get("/api/v1/institutions").status_code == 403


def test_institutions_wrong_api_key_returns_403():
    assert client.get("/api/v1/institutions", headers={"X-API-Key": "bad"}).status_code == 403


def test_predict_endpoint_valid():
    r = client.post("/api/v1/predict", json=BASE, headers=AUTH).json()
    assert "readmission_risk" in r
    assert r["patient_id"] == "TEST001"


def test_predict_returns_valid_risk_level():
    r = client.post("/api/v1/predict", json=BASE, headers=AUTH).json()
    assert r["risk_level"] in {"LOW", "MEDIUM", "HIGH"}


def test_predict_risk_score_in_valid_range():
    r = client.post("/api/v1/predict", json=BASE, headers=AUTH).json()
    assert 0.0 <= r["readmission_risk"] <= 1.0


def test_predict_high_risk_patient():
    # An elderly patient with many conditions, many medications and prior inpatient stays. The
    # model trained on data/processed/patients.csv scores this patient above the HIGH cutoff.
    payload = {
        **BASE,
        "age": 75,
        "conditions": [
            "diabetes",
            "CHF",
            "hypertension",
            "CKD",
            "COPD",
            "atrial_fibrillation",
            "depression",
            "anemia",
        ],
        "medications": [
            "m1",
            "m2",
            "m3",
            "m4",
            "m5",
            "m6",
            "m7",
            "m8",
            "m9",
            "m10",
            "m11",
            "m12",
            "m13",
            "m14",
            "m15",
            "m16",
        ],
        "recent_encounters": 3,
    }
    r = client.post("/api/v1/predict", json=payload, headers=AUTH).json()
    assert r["risk_level"] == "HIGH"
    assert r["readmission_risk"] >= 0.6


def test_predict_low_risk_patient():
    payload = {**BASE, "age": 30, "conditions": [], "medications": [], "recent_encounters": 0}
    r = client.post("/api/v1/predict", json=payload, headers=AUTH).json()
    assert r["risk_level"] == "LOW"


def test_predict_age_zero():
    payload = {**BASE, "age": 0, "conditions": [], "medications": [], "recent_encounters": 0}
    r = client.post("/api/v1/predict", json=payload, headers=AUTH)
    assert r.status_code == 200
    assert r.json()["risk_level"] == "LOW"


def test_predict_empty_conditions_and_medications():
    payload = {**BASE, "conditions": [], "medications": []}
    assert client.post("/api/v1/predict", json=payload, headers=AUTH).status_code == 200


def test_predict_endpoint_invalid_missing_fields():
    assert client.post("/api/v1/predict", json={"age": 65}, headers=AUTH).status_code == 422


def test_institutions_endpoint():
    r = client.get("/api/v1/institutions", headers=AUTH).json()
    assert len(r["institutions"]) == 3


def test_institutions_contains_expected_ids():
    r = client.get("/api/v1/institutions", headers=AUTH).json()
    assert {i["id"] for i in r["institutions"]} == {"klinik_a", "klinik_b", "klinik_c"}


def test_ingest_valid_fhir_records():
    records = [
        {"resourceType": "Patient", "id": "test-001", "gender": "male", "birthDate": "1960-01-01"}
    ]
    r = client.post("/api/v1/data/ingest", json=records, headers=AUTH).json()
    assert r["accepted"] == 1
    assert r["rejected"] == 0


def test_ingest_invalid_resource_type():
    records = [
        {
            "resourceType": "Observation",
            "id": "obs-001",
            "gender": "female",
            "birthDate": "1970-05-10",
        }
    ]
    r = client.post("/api/v1/data/ingest", json=records, headers=AUTH).json()
    assert r["rejected"] == 1
    assert len(r["errors"]) == 1


def test_ingest_missing_api_key_returns_403():
    records = [{"resourceType": "Patient", "id": "x", "gender": "male", "birthDate": "1960-01-01"}]
    assert client.post("/api/v1/data/ingest", json=records).status_code == 403


def test_ingest_empty_list_returns_zero_counts():
    r = client.post("/api/v1/data/ingest", json=[], headers=AUTH).json()
    assert r == {"accepted": 0, "rejected": 0, "errors": []}


def _token(username, password):
    r = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200
    return r.json()["token"]


def _bearer(username, password):
    return {"Authorization": f"Bearer {_token(username, password)}"}


def test_login_success_returns_token_and_role():
    r = client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin123"}).json()
    assert r["role"] == "admin"
    assert r["token"]


def test_login_wrong_password_returns_401():
    r = client.post("/api/v1/auth/login", json={"username": "admin", "password": "wrong"})
    assert r.status_code == 401


def test_me_without_token_returns_401():
    assert client.get("/api/v1/auth/me").status_code == 401


def test_me_with_invalid_token_returns_401():
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": "Bearer garbage"}).status_code
        == 401
    )


def test_predict_accepts_jwt_bearer_token():
    r = client.post("/api/v1/predict", json=BASE, headers=_bearer("analyst", "analyst123"))
    assert r.status_code == 200


def test_admin_users_forbidden_for_non_admin():
    assert (
        client.get("/api/v1/admin/users", headers=_bearer("analyst", "analyst123")).status_code
        == 403
    )


def test_admin_users_allowed_for_admin():
    r = client.get("/api/v1/admin/users", headers=_bearer("admin", "admin123"))
    assert r.status_code == 200
    assert any(u["username"] == "admin" for u in r.json()["users"])


def test_create_user_rejects_invalid_role():
    r = client.post(
        "/api/v1/admin/users",
        json={"username": "x", "password": "a-long-enough-password", "role": "superuser"},
        headers=_bearer("admin", "admin123"),
    )
    assert r.status_code == 400


def test_create_user_rejects_short_password():
    r = client.post(
        "/api/v1/admin/users",
        json={"username": "shorty", "password": "abc", "role": "analyst"},
        headers=_bearer("admin", "admin123"),
    )
    assert r.status_code == 422


def test_model_info_reports_random_forest():
    r = client.get("/api/v1/model/info", headers=_bearer("admin", "admin123")).json()
    assert r["model_type"] == "RandomForestClassifier"
    assert r["n_estimators"] == 100


# --- The model drives the prediction -------------------------------------------------------


def test_predict_returns_the_models_probability(constant_model):
    constant_model(0.7312)
    body = client.post("/api/v1/predict", json=BASE, headers=AUTH).json()
    assert body["readmission_risk"] == 0.7312
    assert body["predicted_readmission"] is True
    assert body["risk_level"] == "HIGH"
    assert body["model_version"] == "test-model"


def test_predict_output_changes_when_the_model_changes(constant_model):
    constant_model(0.9, version="model-a")
    high = client.post("/api/v1/predict", json=BASE, headers=AUTH).json()

    constant_model(0.05, version="model-b")
    low = client.post("/api/v1/predict", json=BASE, headers=AUTH).json()

    assert high["readmission_risk"] != low["readmission_risk"]
    assert (high["risk_level"], low["risk_level"]) == ("HIGH", "LOW")
    assert high["predicted_readmission"] is True
    assert low["predicted_readmission"] is False
    assert high["model_version"] != low["model_version"]


def test_predict_risk_band_is_derived_from_the_model_score(constant_model):
    for probability, expected in [(0.10, "LOW"), (0.45, "MEDIUM"), (0.85, "HIGH")]:
        constant_model(probability)
        body = client.post("/api/v1/predict", json=BASE, headers=AUTH).json()
        assert body["readmission_risk"] == probability
        assert body["risk_level"] == expected


def test_predict_confidence_is_the_chosen_class_probability(constant_model):
    constant_model(0.2)
    body = client.post("/api/v1/predict", json=BASE, headers=AUTH).json()
    assert body["confidence"] == 0.8


def test_predict_matches_calling_the_loaded_model_directly():
    body = client.post("/api/v1/predict", json=BASE, headers=AUTH).json()
    features = {
        "age": BASE["age"],
        "num_conditions": len(BASE["conditions"]),
        "num_medications": len(BASE["medications"]),
        "recent_encounters": BASE["recent_encounters"],
        "gender_encoded": 1,
    }
    direct = api._load_model().predict_proba(features)
    assert body["readmission_risk"] == round(direct, 4)


def test_predict_rejects_out_of_range_age():
    assert (
        client.post("/api/v1/predict", json={**BASE, "age": 500}, headers=AUTH).status_code == 422
    )


# --- The prediction is persisted to the database ---------------------------------------------


def test_prediction_is_written_to_the_database():
    with session_scope() as session:
        before = session.scalar(select(func.count(Prediction.id)))

    payload = {**BASE, "patient_id": "AUDIT-001", "institution_id": "klinik_a"}
    body = client.post("/api/v1/predict", json=payload, headers=AUTH).json()

    with session_scope() as session:
        after = session.scalar(select(func.count(Prediction.id)))
        row = session.scalars(
            select(Prediction).where(Prediction.patient_id == "AUDIT-001").order_by(Prediction.id)
        ).all()[-1]

    assert after == before + 1
    assert row.institution_id == "klinik_a"
    assert row.risk_level == body["risk_level"]
    assert round(row.probability, 4) == body["readmission_risk"]
    assert row.model_version == body["model_version"]
    assert row.created_at is not None


def test_prediction_records_the_calling_identity():
    client.post(
        "/api/v1/predict",
        json={**BASE, "patient_id": "AUDIT-JWT"},
        headers=_bearer("analyst", "analyst123"),
    )
    with session_scope() as session:
        row = session.scalars(select(Prediction).where(Prediction.patient_id == "AUDIT-JWT")).all()[
            -1
        ]
    assert row.requested_by == "analyst"


def test_api_key_caller_is_recorded_without_storing_the_key():
    client.post("/api/v1/predict", json={**BASE, "patient_id": "AUDIT-KEY"}, headers=AUTH)
    with session_scope() as session:
        row = session.scalars(select(Prediction).where(Prediction.patient_id == "AUDIT-KEY")).all()[
            -1
        ]
    assert row.requested_by.startswith("api-key:")
    assert "dev-key-klinik_a" not in row.requested_by


def test_predictions_endpoint_returns_the_newest_row_first():
    token = _bearer("admin", "admin123")
    client.post("/api/v1/predict", json={**BASE, "patient_id": "AUDIT-LIST"}, headers=AUTH)
    rows = client.get("/api/v1/predictions?limit=1", headers=token).json()
    assert isinstance(rows, list)
    assert len(rows) == 1
    assert rows[0]["patient_id"] == "AUDIT-LIST"


def test_predictions_endpoint_respects_the_limit():
    token = _bearer("admin", "admin123")
    for index in range(3):
        client.post(
            "/api/v1/predict", json={**BASE, "patient_id": f"AUDIT-LIMIT-{index}"}, headers=AUTH
        )
    rows = client.get("/api/v1/predictions?limit=2", headers=token).json()
    assert [r["patient_id"] for r in rows] == ["AUDIT-LIMIT-2", "AUDIT-LIMIT-1"]


def test_predictions_endpoint_requires_a_token():
    assert client.get("/api/v1/predictions").status_code == 401


def test_institutions_count_reflects_stored_predictions():
    before = {
        i["id"]: i["predictions_served"]
        for i in client.get("/api/v1/institutions", headers=AUTH).json()["institutions"]
    }
    client.post(
        "/api/v1/predict",
        json={**BASE, "patient_id": "AUDIT-C", "institution_id": "klinik_c"},
        headers=AUTH,
    )
    after = {
        i["id"]: i["predictions_served"]
        for i in client.get("/api/v1/institutions", headers=AUTH).json()["institutions"]
    }
    assert after["klinik_c"] == before["klinik_c"] + 1


def test_readiness_probe_reports_the_database():
    body = client.get("/health/ready").json()
    assert body["status"] == "ready"
    assert body["database"] == "up"


# --- Authentication ---------------------------------------------------------------------------


def test_password_is_stored_hashed_not_in_plain_text():
    with session_scope() as session:
        admin = session.scalar(select(User).where(User.username == "admin"))
    assert admin is not None
    assert admin.password_hash != "admin123"
    assert admin.password_hash.startswith("$2b$")


def test_expired_token_is_rejected():
    expired = api.make_token("admin", "admin", ttl_hours=-1)
    r = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired}"})
    assert r.status_code == 401


def test_token_from_another_secret_is_rejected():
    from jose import jwt

    forged = jwt.encode(
        {
            "sub": "admin",
            "role": "admin",
            "exp": datetime.now(timezone.utc) + timedelta(hours=1),
        },
        "a-different-secret-entirely",
        algorithm="HS256",
    )
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code
        == 401
    )


def test_created_user_can_log_in_and_has_the_given_role():
    created = client.post(
        "/api/v1/admin/users",
        json={"username": "new-analyst", "password": "another-good-password", "role": "analyst"},
        headers=_bearer("admin", "admin123"),
    )
    assert created.status_code == 201
    login = client.post(
        "/api/v1/auth/login",
        json={"username": "new-analyst", "password": "another-good-password"},
    ).json()
    assert login["role"] == "analyst"
    assert (
        client.get(
            "/api/v1/admin/users", headers=_bearer("new-analyst", "another-good-password")
        ).status_code
        == 403
    )


def test_duplicate_username_is_rejected():
    r = client.post(
        "/api/v1/admin/users",
        json={"username": "admin", "password": "another-good-password", "role": "analyst"},
        headers=_bearer("admin", "admin123"),
    )
    assert r.status_code == 409


def test_deleted_user_can_no_longer_log_in():
    client.post(
        "/api/v1/admin/users",
        json={"username": "temp-user", "password": "temp-user-password", "role": "analyst"},
        headers=_bearer("admin", "admin123"),
    )
    with session_scope() as session:
        user_id = session.scalar(select(User.id).where(User.username == "temp-user"))
    assert (
        client.delete(
            f"/api/v1/admin/users/{user_id}", headers=_bearer("admin", "admin123")
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/auth/login", json={"username": "temp-user", "password": "temp-user-password"}
        ).status_code
        == 401
    )


def test_admin_cannot_delete_their_own_account():
    with session_scope() as session:
        admin_id = session.scalar(select(User.id).where(User.username == "admin"))
    r = client.delete(f"/api/v1/admin/users/{admin_id}", headers=_bearer("admin", "admin123"))
    assert r.status_code == 400


# --- FHIR validation at the boundary ---------------------------------------------------------


def test_ingest_rejects_missing_birth_date():
    records = [{"resourceType": "Patient", "id": "p-1", "gender": "male"}]
    body = client.post("/api/v1/data/ingest", json=records, headers=AUTH).json()
    assert body["accepted"] == 0
    assert body["rejected"] == 1
    assert any("birthDate" in e for e in body["errors"])


def test_ingest_rejects_unknown_gender_code():
    records = [{"resourceType": "Patient", "id": "p-2", "gender": "M", "birthDate": "1960-01-01"}]
    body = client.post("/api/v1/data/ingest", json=records, headers=AUTH).json()
    assert body["rejected"] == 1
    assert any("gender" in e for e in body["errors"])


def test_ingest_rejects_malformed_birth_date():
    records = [
        {"resourceType": "Patient", "id": "p-3", "gender": "male", "birthDate": "01/01/1960"}
    ]
    body = client.post("/api/v1/data/ingest", json=records, headers=AUTH).json()
    assert body["rejected"] == 1
    assert any("birthDate" in e for e in body["errors"])


def test_ingest_rejects_an_element_the_patient_resource_does_not_define():
    records = [
        {
            "resourceType": "Patient",
            "id": "p-5",
            "gender": "male",
            "birthDate": "1960-01-01",
            "bloodType": "O+",
        }
    ]
    body = client.post("/api/v1/data/ingest", json=records, headers=AUTH).json()
    assert body["rejected"] == 1
    assert any("bloodType" in e and "Extra inputs are not permitted" in e for e in body["errors"])


def test_ingest_rejects_a_wrongly_shaped_nested_element():
    records = [
        {
            "resourceType": "Patient",
            "id": "p-6",
            "gender": "male",
            "birthDate": "1960-01-01",
            "name": [{"family": 5}],
        }
    ]
    body = client.post("/api/v1/data/ingest", json=records, headers=AUTH).json()
    assert body["rejected"] == 1
    assert any("name.0.family" in e for e in body["errors"])


def test_ingest_accepts_a_fuller_but_valid_patient():
    records = [
        {
            "resourceType": "Patient",
            "id": "p-7",
            "gender": "female",
            "birthDate": "1982-03-04",
            "active": True,
            "name": [{"family": "Doe", "given": ["Jane"]}],
            "telecom": [{"system": "email", "value": "jane@example.org"}],
        }
    ]
    body = client.post("/api/v1/data/ingest", json=records, headers=AUTH).json()
    assert (body["accepted"], body["rejected"]) == (1, 0)


def test_ingest_rejects_future_birth_date():
    future = (datetime.now(timezone.utc) + timedelta(days=365)).date().isoformat()
    records = [{"resourceType": "Patient", "id": "p-4", "gender": "male", "birthDate": future}]
    body = client.post("/api/v1/data/ingest", json=records, headers=AUTH).json()
    assert body["rejected"] == 1
    assert any("future" in e for e in body["errors"])


def test_ingest_accepts_a_mixed_batch_and_reports_both_counts():
    records = [
        {"resourceType": "Patient", "id": "good-1", "gender": "female", "birthDate": "1975-04-02"},
        {"resourceType": "Observation", "id": "bad-1", "gender": "male", "birthDate": "1975-04-02"},
    ]
    body = client.post("/api/v1/data/ingest", json=records, headers=AUTH).json()
    assert (body["accepted"], body["rejected"]) == (1, 1)
    assert any("resourceType" in e for e in body["errors"])


def test_model_info_reports_the_recorded_roc_auc():
    body = client.get("/api/v1/model/info", headers=_bearer("admin", "admin123")).json()
    assert body["model_source"].startswith("file:")
    assert body["roc_auc"] is not None
    assert 0.0 <= body["roc_auc"] <= 1.0
