"""Database engine, schema and session handling.

The API keeps two things in the database: the user accounts it authenticates against, and an
append-only audit row for every prediction it serves. Both are required for the service to
work, so the database is a hard dependency rather than an optional extra.

``DATABASE_URL`` selects the backend. It defaults to a local SQLite file so a clean checkout
runs with no services started. docker-compose, Kubernetes and CI point it at PostgreSQL.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone

from sqlalchemy import (
    DateTime,
    Float,
    Integer,
    String,
    UniqueConstraint,
    create_engine,
    text,
)
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool

logger = logging.getLogger(__name__)

DEFAULT_DATABASE_URL = "sqlite:///data/healthalliance.db"

# PostgreSQL pool settings. pool_pre_ping discards connections the server closed underneath us,
# which is what happens when a managed database restarts or an idle timeout fires.
POOL_SIZE = int(os.getenv("DB_POOL_SIZE", "5"))
MAX_OVERFLOW = int(os.getenv("DB_MAX_OVERFLOW", "10"))
POOL_RECYCLE_SECONDS = int(os.getenv("DB_POOL_RECYCLE", "1800"))
POOL_TIMEOUT_SECONDS = int(os.getenv("DB_POOL_TIMEOUT", "10"))


class Base(DeclarativeBase):
    pass


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    """An account that can authenticate against the API."""

    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("username", name="uq_users_username"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )


class Prediction(Base):
    """One served prediction, kept as an audit trail.

    Everything needed to reconstruct the decision is stored: the inputs, the model score, the
    band that was returned, the version of the model that produced it and who asked.
    """

    __tablename__ = "predictions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    patient_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    institution_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    age: Mapped[int] = mapped_column(Integer, nullable=False)
    gender: Mapped[str] = mapped_column(String(16), nullable=False)
    num_conditions: Mapped[int] = mapped_column(Integer, nullable=False)
    num_medications: Mapped[int] = mapped_column(Integer, nullable=False)
    recent_encounters: Mapped[int] = mapped_column(Integer, nullable=False)
    probability: Mapped[float] = mapped_column(Float, nullable=False)
    predicted_class: Mapped[int] = mapped_column(Integer, nullable=False)
    risk_level: Mapped[str] = mapped_column(String(8), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    model_version: Mapped[str] = mapped_column(String(128), nullable=False)
    model_source: Mapped[str] = mapped_column(String(128), nullable=False)
    requested_by: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, index=True
    )


class FollowUpDecision(Base):
    """What a member of staff decided about one step of the discharge list."""

    __tablename__ = "followup_decisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    patient_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    step: Mapped[str] = mapped_column(String(32), nullable=False)
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    reason: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    decided_by: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )


class IngestedRecord(Base):
    """One FHIR Patient resource that passed validation at the ingest boundary.

    This is the structured, queryable index of what has been ingested. The resource payload
    itself is not stored here. The Airflow DAG writes the payload to the S3-compatible object
    store and records the object key in ``object_key``, so a row can be traced back to the
    bytes it describes. Rejected records are never written.
    """

    __tablename__ = "ingested_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    resource_type: Mapped[str] = mapped_column(String(32), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    institution_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    gender: Mapped[str | None] = mapped_column(String(16), nullable=True)
    # Kept as text, because a FHIR date may be YYYY, YYYY-MM or YYYY-MM-DD.
    birth_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    object_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    received_by: Mapped[str] = mapped_column(String(64), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, index=True
    )


_engine: Engine | None = None
_SessionFactory: sessionmaker[Session] | None = None


def database_url() -> str:
    return os.getenv("DATABASE_URL") or DEFAULT_DATABASE_URL


def _make_engine(url: str) -> Engine:
    if url.startswith("sqlite"):
        # A file-backed SQLite database is shared across the API's threads, and an in-memory one
        # only survives if every connection is the same one.
        connect_args = {"check_same_thread": False}
        if ":memory:" in url:
            return create_engine(url, connect_args=connect_args, poolclass=StaticPool)
        path = url.split("sqlite:///", 1)[-1]
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        return create_engine(url, connect_args=connect_args)
    return create_engine(
        url,
        pool_size=POOL_SIZE,
        max_overflow=MAX_OVERFLOW,
        pool_recycle=POOL_RECYCLE_SECONDS,
        pool_timeout=POOL_TIMEOUT_SECONDS,
        pool_pre_ping=True,
    )


def get_engine() -> Engine:
    """Return the process-wide engine, creating it on first use."""
    global _engine, _SessionFactory
    if _engine is None:
        url = database_url()
        _engine = _make_engine(url)
        _SessionFactory = sessionmaker(bind=_engine, expire_on_commit=False)
        logger.info("Database engine created for %s", url.split("@")[-1])
    return _engine


def reset_engine() -> None:
    """Drop the cached engine so a new DATABASE_URL takes effect. Used by tests."""
    global _engine, _SessionFactory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _SessionFactory = None


def init_db() -> None:
    """Create any missing tables. Safe to call on every start."""
    Base.metadata.create_all(get_engine())


def ping() -> bool:
    """Return True when the database answers a trivial query."""
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError as exc:
        logger.warning("Database ping failed: %s", exc)
        return False


@contextmanager
def session_scope() -> Iterator[Session]:
    """Transactional scope around a series of operations."""
    get_engine()
    assert _SessionFactory is not None
    session = _SessionFactory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_session() -> Iterator[Session]:
    """FastAPI dependency yielding a session that is committed or rolled back per request."""
    with session_scope() as session:
        yield session
