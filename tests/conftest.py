"""Shared test setup.

The API refuses to start without JWT_SECRET, so it is set here before ``src.api.main`` is
imported. DATABASE_URL points at a throwaway SQLite file unless the environment already sets
one, which is how CI runs the same suite against a real PostgreSQL instance.
"""

import os
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

os.environ.setdefault("API_KEYS", "dev-key-klinik_a,dev-key-klinik_b,dev-key-klinik_c")
os.environ.setdefault("JWT_SECRET", "test-secret-not-used-outside-the-test-suite")
os.environ.setdefault("MODEL_OUTPUT_PATH", "models/readmission_model.pkl")

if not os.environ.get("DATABASE_URL"):
    _db_dir = tempfile.mkdtemp(prefix="healthalliance-tests-")
    os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_db_dir, 'test.db')}"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from src.api.main import app  # noqa: E402
from src.db import Base, get_engine, init_db, session_scope  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def running_app():
    """Start from an empty schema and run the application's real startup once per session.

    Entering the TestClient context runs the lifespan handler, so the tests exercise the same
    table creation, user seeding and model loading that a real start performs.
    """
    engine = get_engine()
    Base.metadata.drop_all(engine)
    init_db()
    with TestClient(app):
        yield
    Base.metadata.drop_all(engine)


@pytest.fixture
def db_session():
    """A session for tests that need to read or write rows directly."""
    with session_scope() as session:
        yield session
