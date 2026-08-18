"""Password hashing, JWT issuing and the seeded user accounts.

Two rules are enforced here rather than left to deployment:

* ``JWT_SECRET`` must come from the environment. There is no default, so a misconfigured
  deployment fails at import time instead of signing tokens with a public value.
* The demo seed accounts are refused when ``APP_ENV=production``.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
from jose import JWTError, jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.db import User

logger = logging.getLogger(__name__)

JWT_ALGO = "HS256"
TOKEN_TTL_HOURS = int(os.getenv("JWT_TTL_HOURS", "8"))
# The two roles this platform grants. They are named for what the account does.
VALID_ROLES = ("admin", "analyst")

# bcrypt cost factor. 12 is the common default in 2024 and costs roughly 0.3 s per hash.
BCRYPT_ROUNDS = int(os.getenv("BCRYPT_ROUNDS", "12"))
# bcrypt hashes at most 72 bytes of input. Longer passwords are rejected rather than silently
# truncated, because silent truncation makes two different passwords equivalent.
MAX_PASSWORD_BYTES = 72

# A real hash of a value nobody knows, used to spend the same time on a missing username as on
# a wrong password. Generated once per process.
_DUMMY_HASH = bcrypt.hashpw(os.urandom(16).hex().encode(), bcrypt.gensalt(rounds=BCRYPT_ROUNDS))


class ConfigurationError(RuntimeError):
    """Raised when the process is not safe to start with the environment it was given."""


def _require_jwt_secret() -> str:
    secret = os.getenv("JWT_SECRET", "").strip()
    if not secret:
        raise ConfigurationError(
            "JWT_SECRET is not set. Generate one with `openssl rand -hex 32` and export it "
            "before starting the API. There is deliberately no default."
        )
    if len(secret) < 16:
        raise ConfigurationError("JWT_SECRET must be at least 16 characters.")
    return secret


JWT_SECRET = _require_jwt_secret()


def hash_password(password: str) -> str:
    """Return a bcrypt hash of ``password``. Raises ValueError if it is too long for bcrypt."""
    encoded = password.encode("utf-8")
    if len(encoded) > MAX_PASSWORD_BYTES:
        raise ValueError(f"password must be at most {MAX_PASSWORD_BYTES} bytes")
    return bcrypt.hashpw(encoded, bcrypt.gensalt(rounds=BCRYPT_ROUNDS)).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Constant-time check of a plaintext password against a stored bcrypt hash."""
    encoded = password.encode("utf-8")
    if len(encoded) > MAX_PASSWORD_BYTES:
        return False
    try:
        return bcrypt.checkpw(encoded, password_hash.encode("utf-8"))
    except ValueError:
        # A stored value that is not a valid bcrypt hash must never authenticate anyone.
        return False


def make_token(username: str, role: str, ttl_hours: int = TOKEN_TTL_HOURS) -> str:
    """Issue a signed JWT that expires ``ttl_hours`` from now."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": username,
        "role": role,
        "iat": now,
        "exp": now + timedelta(hours=ttl_hours),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGO)


def decode_token(token: str) -> dict[str, Any]:
    """Decode and verify a JWT. Raises :class:`jose.JWTError` when invalid or expired."""
    return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGO])


def authenticate(session: Session, username: str, password: str) -> User | None:
    """Return the user when the password matches, otherwise None."""
    user = session.scalar(select(User).where(User.username == username))
    if user is None:
        # Spend the same time as a real verification so the response does not leak whether the
        # username exists.
        bcrypt.checkpw(password.encode("utf-8")[:MAX_PASSWORD_BYTES], _DUMMY_HASH)
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user


def _seed_account(
    name_var: str, name_default: str, pw_var: str, pw_default: str
) -> tuple[str, str]:
    return os.getenv(name_var, name_default), os.getenv(pw_var, pw_default)


def seed_users(session: Session) -> int:
    """Create the initial accounts if the users table is empty. Returns how many were created.

    Credentials come from the environment. The built-in demo values are rejected outright when
    ``APP_ENV=production`` so a production deployment cannot inherit them by accident.
    """
    if session.scalar(select(User).limit(1)) is not None:
        return 0

    admin_user, admin_pw = _seed_account("ADMIN_USERNAME", "admin", "ADMIN_PASSWORD", "admin123")
    analyst_user, analyst_pw = _seed_account(
        "ANALYST_USERNAME", "analyst", "ANALYST_PASSWORD", "analyst123"
    )

    if os.getenv("APP_ENV", "development").lower() == "production":
        if admin_pw == "admin123" or analyst_pw == "analyst123":
            raise ConfigurationError(
                "Refusing to seed the demo passwords with APP_ENV=production. "
                "Set ADMIN_PASSWORD and ANALYST_PASSWORD."
            )

    session.add_all(
        [
            User(username=admin_user, password_hash=hash_password(admin_pw), role="admin"),
            User(username=analyst_user, password_hash=hash_password(analyst_pw), role="analyst"),
        ]
    )
    session.flush()
    logger.info("Seeded users '%s' (admin) and '%s' (analyst)", admin_user, analyst_user)
    return 2


__all__ = [
    "ConfigurationError",
    "JWTError",
    "JWT_ALGO",
    "TOKEN_TTL_HOURS",
    "VALID_ROLES",
    "authenticate",
    "decode_token",
    "hash_password",
    "make_token",
    "seed_users",
    "verify_password",
]
