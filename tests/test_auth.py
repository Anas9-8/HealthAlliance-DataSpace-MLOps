"""Unit tests for password hashing, token issuing and the startup configuration checks."""

import pytest
from jose import JWTError

from src.auth import (
    VALID_ROLES,
    ConfigurationError,
    _require_jwt_secret,
    authenticate,
    decode_token,
    hash_password,
    make_token,
    seed_users,
    verify_password,
)
from src.db import User


def test_hash_password_is_salted_and_not_reversible():
    first = hash_password("correct-horse-battery")
    second = hash_password("correct-horse-battery")
    assert first != second
    assert "correct-horse-battery" not in first
    assert first.startswith("$2b$")


def test_verify_password_accepts_the_right_password():
    assert verify_password("correct-horse-battery", hash_password("correct-horse-battery"))


def test_verify_password_rejects_the_wrong_password():
    assert not verify_password("wrong", hash_password("correct-horse-battery"))


def test_verify_password_rejects_a_non_hash():
    assert not verify_password("anything", "admin123")


def test_hash_password_rejects_input_longer_than_bcrypt_supports():
    with pytest.raises(ValueError, match="at most 72 bytes"):
        hash_password("x" * 73)


def test_jwt_secret_is_required(monkeypatch):
    monkeypatch.delenv("JWT_SECRET", raising=False)
    with pytest.raises(ConfigurationError, match="JWT_SECRET is not set"):
        _require_jwt_secret()


def test_jwt_secret_must_be_long_enough(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "short")
    with pytest.raises(ConfigurationError, match="at least 16 characters"):
        _require_jwt_secret()


def test_token_round_trips():
    claims = decode_token(make_token("someone", "analyst"))
    assert claims["sub"] == "someone"
    assert claims["role"] == "analyst"
    assert "exp" in claims


def test_expired_token_raises():
    with pytest.raises(JWTError):
        decode_token(make_token("someone", "analyst", ttl_hours=-1))


def test_authenticate_returns_none_for_unknown_user(db_session):
    assert authenticate(db_session, "nobody-at-all", "whatever") is None


def test_authenticate_returns_none_for_wrong_password(db_session):
    assert authenticate(db_session, "admin", "not-the-password") is None


def test_authenticate_returns_the_user_for_the_right_password(db_session):
    user = authenticate(db_session, "admin", "admin123")
    assert user is not None
    assert user.role == "admin"


def test_the_two_seeded_accounts_hold_the_two_roles(db_session):
    """The platform grants exactly two roles, administrator and analyst."""
    assert VALID_ROLES == ("admin", "analyst")
    admin = authenticate(db_session, "admin", "admin123")
    analyst = authenticate(db_session, "analyst", "analyst123")
    assert admin is not None and analyst is not None
    assert {admin.role, analyst.role} == set(VALID_ROLES)


def test_seed_users_is_idempotent(db_session):
    assert db_session.query(User).count() > 0
    assert seed_users(db_session) == 0


def test_seed_users_refuses_demo_passwords_in_production(monkeypatch, db_session):
    monkeypatch.setenv("APP_ENV", "production")
    db_session.query(User).delete()
    db_session.flush()
    with pytest.raises(ConfigurationError, match="Refusing to seed the demo passwords"):
        seed_users(db_session)
    db_session.rollback()
