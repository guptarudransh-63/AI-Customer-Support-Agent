"""FastAPI dependencies for authentication, role-based access control, and DB sessions."""

from __future__ import annotations

from typing import Optional

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.exceptions import AuthenticationError, AuthorizationError
from app.core.security import AgentRole, decode_access_token, has_role_permission
from app.db.session import get_db
from app.models import Agent

bearer_scheme = HTTPBearer(auto_error=False)


def get_optional_agent(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> Optional[Agent]:
    """Return authenticated Agent if a valid Bearer JWT is supplied, else None."""
    if not credentials:
        return None
    try:
        payload = decode_access_token(credentials.credentials)
        agent_id = int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None
    agent = db.get(Agent, agent_id)
    if not agent or not agent.is_active:
        return None
    return agent


def get_current_agent(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> Agent:
    """Require a valid authenticated support staff JWT."""
    if not credentials:
        raise AuthenticationError("Missing Bearer authentication token.")
    try:
        payload = decode_access_token(credentials.credentials)
        agent_id = int(payload["sub"])
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Authentication token has expired.") from exc
    except (jwt.PyJWTError, KeyError, ValueError) as exc:
        raise AuthenticationError("Invalid authentication token.") from exc

    agent = db.get(Agent, agent_id)
    if not agent or not agent.is_active:
        raise AuthenticationError("Authenticated staff account is inactive or missing.")
    return agent


def require_role(minimum_role: AgentRole):
    """Dependency factory enforcing a minimum role level."""

    def _checker(agent: Agent = Depends(get_current_agent)) -> Agent:
        if not has_role_permission(agent.role, minimum_role):
            raise AuthorizationError(
                f"This action requires '{minimum_role.value}' role or higher."
            )
        return agent

    return _checker
