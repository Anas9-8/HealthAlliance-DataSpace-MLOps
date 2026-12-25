"""Tests for the database layer itself.

These run against whatever ``DATABASE_URL`` is set to. Locally that is a temporary SQLite file.
In CI the ``postgres-tests`` job points it at a real PostgreSQL 15 service, so the same
assertions are checked against the database the deployment actually uses.
"""

import os

from fastapi.testclient import TestClient
from sqlalchemy import inspect, select
from sqlalchemy.exc import SQLAlchemyError

from src.api.main import app
from src.data import payload_hash
from src.db import (
    IngestedRecord,
    Prediction,
    User,
    database_url,
    get_engine,
    get_session,
    ping,
    session_scope,
)

client = TestClient(app)
AUTH = {"X-API-Key": "dev-key-klinik_a"}
BASE = {
    "patient_id": "DBTEST",
    "age": 70,
    "gender": "female",
    "recent_encounters": 2,
    "conditions": ["diabetes"],
    "medications": ["metformin"],
}


def test_expected_tables_exist():
    tables = set(inspect(get_engine()).get_table_names())
    assert {"users", "predictions", "ingested_records"} <= tables


def test_ping_succeeds():
    assert ping() is True


def test_username_is_unique():
    with session_scope() as session:
        existing = session.scalar(select(User).where(User.username == "admin"))
        assert existing is not None
    try:
        with session_scope() as session:
            session.add(User(username="admin", password_hash="x", role="user"))
    except SQLAlchemyError:
        pass
    else:
        raise AssertionError("a duplicate username should not be insertable")


def test_prediction_row_carries_the_model_version_and_a_timestamp():
    client.post("/api/v1/predict", json={**BASE, "patient_id": "DBTEST-1"}, headers=AUTH)
    with session_scope() as session:
        row = session.scalars(select(Prediction).where(Prediction.patient_id == "DBTEST-1")).all()[
            -1
        ]
    assert row.model_version
    assert row.model_source
    assert row.created_at is not None


def test_predict_returns_503_when_the_store_is_unavailable():
    """The audit trail is not optional. A failed write must not be reported as a success."""

    class _BrokenSession:
        def add(self, _obj):
            raise SQLAlchemyError("simulated database outage")

        def flush(self):
            raise SQLAlchemyError("simulated database outage")

        def scalar(self, *_args, **_kwargs):
            return 0

        def scalars(self, *_args, **_kwargs):
            raise SQLAlchemyError("simulated database outage")

        def execute(self, *_args, **_kwargs):
            raise SQLAlchemyError("simulated database outage")

    app.dependency_overrides[get_session] = lambda: _BrokenSession()
    try:
        r = client.post("/api/v1/predict", json={**BASE, "patient_id": "DBTEST-2"}, headers=AUTH)
    finally:
        app.dependency_overrides.pop(get_session, None)
    assert r.status_code == 503

    with session_scope() as session:
        assert session.scalar(select(Prediction).where(Prediction.patient_id == "DBTEST-2")) is None


def test_database_url_is_taken_from_the_environment():
    assert database_url() == os.environ["DATABASE_URL"]


# --- Ingested records are indexed in the database -------------------------------------------


def _ingest(records, institution=None):
    url = "/api/v1/data/ingest"
    if institution:
        url += f"?institution_id={institution}"
    return client.post(url, json=records, headers=AUTH)


def test_accepted_record_creates_a_row():
    record = {
        "resourceType": "Patient",
        "id": "ing-accept-1",
        "gender": "female",
        "birthDate": "1971-02-03",
    }
    body = _ingest([record], institution="klinik_a").json()
    assert (body["accepted"], body["rejected"]) == (1, 0)

    with session_scope() as session:
        row = session.scalar(
            select(IngestedRecord).where(IngestedRecord.resource_id == "ing-accept-1")
        )
    assert row is not None
    assert row.resource_type == "Patient"
    assert row.institution_id == "klinik_a"
    assert row.gender == "female"
    assert row.birth_date == "1971-02-03"
    assert row.source == "api"
    assert row.received_by.startswith("api-key:")
    assert row.payload_hash == payload_hash(record)
    assert row.received_at is not None


def test_rejected_record_creates_no_row():
    record = {"resourceType": "Patient", "id": "ing-reject-1", "gender": "M"}
    body = _ingest([record]).json()
    assert (body["accepted"], body["rejected"]) == (0, 1)

    with session_scope() as session:
        assert (
            session.scalar(
                select(IngestedRecord).where(IngestedRecord.resource_id == "ing-reject-1")
            )
            is None
        )


def test_mixed_batch_indexes_only_the_accepted_records():
    good = {
        "resourceType": "Patient",
        "id": "ing-mixed-good",
        "gender": "male",
        "birthDate": "1980-01-01",
    }
    bad = {"resourceType": "Patient", "id": "ing-mixed-bad", "gender": "male", "extra": 1}
    body = _ingest([good, bad], institution="klinik_b").json()
    assert (body["accepted"], body["rejected"]) == (1, 1)

    with session_scope() as session:
        ids = set(
            session.scalars(
                select(IngestedRecord.resource_id).where(
                    IngestedRecord.resource_id.in_(["ing-mixed-good", "ing-mixed-bad"])
                )
            ).all()
        )
    assert ids == {"ing-mixed-good"}


def test_ingested_records_are_queryable_by_institution():
    _ingest(
        [
            {
                "resourceType": "Patient",
                "id": "ing-C-1",
                "gender": "other",
                "birthDate": "1990",
            }
        ],
        institution="klinik_c",
    )
    token = client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "admin123"}
    ).json()["token"]
    rows = client.get(
        "/api/v1/data/ingested?institution_id=klinik_c&limit=10",
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    assert rows
    assert all(r["institution_id"] == "klinik_c" for r in rows)
    assert any(r["resource_id"] == "ing-C-1" for r in rows)


def test_ingested_listing_requires_a_token():
    assert client.get("/api/v1/data/ingested").status_code == 401


def test_ingest_returns_503_when_the_index_cannot_be_written():
    class _BrokenSession:
        def add_all(self, _rows):
            raise SQLAlchemyError("simulated outage")

        def flush(self):
            raise SQLAlchemyError("simulated outage")

    record = {
        "resourceType": "Patient",
        "id": "ing-outage-1",
        "gender": "male",
        "birthDate": "1960-01-01",
    }
    app.dependency_overrides[get_session] = lambda: _BrokenSession()
    try:
        response = _ingest([record])
    finally:
        app.dependency_overrides.pop(get_session, None)
    assert response.status_code == 503

    with session_scope() as session:
        assert (
            session.scalar(
                select(IngestedRecord).where(IngestedRecord.resource_id == "ing-outage-1")
            )
            is None
        )
