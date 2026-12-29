"""Authentication and staff account management service."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import AuthenticationError, ConflictError
from app.core.security import create_access_token, hash_password, verify_password
from app.models import Agent
from app.schemas.auth import AgentCreateRequest
from app.services.audit_service import record_audit


def authenticate_agent(db: Session, email: str, password: str) -> tuple[Agent, str]:
    """Authenticate an active agent by email/password and return (agent, jwt_token)."""
    normalized_email = email.strip().lower()
    agent = db.scalar(select(Agent).where(Agent.email == normalized_email))
    if not agent or not agent.is_active or not verify_password(password, agent.password_hash):
        raise AuthenticationError("Invalid email or password.")

    token = create_access_token(
        subject=str(agent.id),
        role=agent.role,
        email=agent.email,
    )
    record_audit(
        db,
        entity_type="agent",
        entity_id=agent.id,
        action="login",
        actor_type="agent",
        actor_id=agent.id,
        actor_email=agent.email,
        details={"role": agent.role},
    )
    db.commit()
    return agent, token


def create_agent(db: Session, payload: AgentCreateRequest, created_by: Agent | None = None) -> Agent:
    """Create a new staff agent account."""
    normalized_email = payload.email.strip().lower()
    existing = db.scalar(select(Agent).where(Agent.email == normalized_email))
    if existing:
        raise ConflictError(f"Agent with email '{normalized_email}' already exists.")

    agent = Agent(
        name=payload.name.strip(),
        email=normalized_email,
        password_hash=hash_password(payload.password),
        role=payload.role,
        department=payload.department.strip(),
        is_active=True,
        is_demo=False,
    )
    db.add(agent)
    db.flush()
    record_audit(
        db,
        entity_type="agent",
        entity_id=agent.id,
        action="agent_created",
        actor_type="agent" if created_by else "system",
        actor_id=created_by.id if created_by else None,
        actor_email=created_by.email if created_by else None,
        details={"role": agent.role, "department": agent.department},
    )
    db.commit()
    db.refresh(agent)
    return agent


def ensure_default_agents(db: Session) -> list[Agent]:
    """Idempotently ensure demo admin and support agent accounts exist."""
    settings = get_settings()
    defaults = [
        {
            "name": "Sarah Chen (Admin)",
            "email": settings.seed_default_admin_email.lower(),
            "password": settings.seed_default_admin_password,
            "role": "admin",
            "department": "Support Operations",
        },
        {
            "name": "Marcus Rivera (Agent)",
            "email": settings.seed_default_agent_email.lower(),
            "password": settings.seed_default_agent_password,
            "role": "agent",
            "department": "Technical Engineering",
        },
        {
            "name": "Elena Novak (Lead)",
            "email": "lead@supportai.example",
            "password": settings.seed_default_agent_password,
            "role": "lead",
            "department": "Billing & Finance",
        },
    ]
    created_or_existing: list[Agent] = []
    for item in defaults:
        agent = db.scalar(select(Agent).where(Agent.email == item["email"]))
        if not agent:
            agent = Agent(
                name=item["name"],
                email=item["email"],
                password_hash=hash_password(item["password"]),
                role=item["role"],
                department=item["department"],
                is_active=True,
                is_demo=True,
            )
            db.add(agent)
            db.flush()
        created_or_existing.append(agent)
    db.commit()
    return created_or_existing
