"""Password hashing, JWT token handling, and role-based access definitions."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Optional

import bcrypt
import jwt

from app.core.config import get_settings


class AgentRole(str, Enum):
    ADMIN = "admin"
    LEAD = "lead"
    AGENT = "agent"
    READONLY = "readonly"


ROLE_LEVEL: dict[AgentRole, int] = {
    AgentRole.READONLY: 1,
    AgentRole.AGENT: 2,
    AgentRole.LEAD: 3,
    AgentRole.ADMIN: 4,
}


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt."""
    salt = bcrypt.gensalt(rounds=10)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    if not plain_password or not hashed_password:
        return False
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(
    subject: str,
    role: str,
    email: str,
    expires_minutes: Optional[int] = None,
) -> str:
    """Issue a signed JWT access token."""
    settings = get_settings()
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=expires_minutes or settings.access_token_expire_minutes
    )
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "email": email,
        "iat": int(datetime.now(timezone.utc).timestamp()),
        "exp": int(expire.timestamp()),
    }
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate a signed JWT access token."""
    settings = get_settings()
    return jwt.decode(token, settings.secret_key, algorithms=["HS256"])


def has_role_permission(user_role: str, minimum_role: AgentRole) -> bool:
    """Check whether user_role meets or exceeds minimum_role."""
    try:
        parsed = AgentRole(user_role)
    except ValueError:
        return False
    return ROLE_LEVEL.get(parsed, 0) >= ROLE_LEVEL.get(minimum_role, 99)
