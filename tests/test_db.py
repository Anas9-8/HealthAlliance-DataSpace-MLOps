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
from src.db import Prediction, User, database_url, get_engine, get_session, ping, session_scope

client = TestClient(app)
AUTH = {"X-API-Key": "dev-key-dkfz"}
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
    assert {"users", "predictions"} <= tables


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
