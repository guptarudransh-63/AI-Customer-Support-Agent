"""Authentication and staff directory endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_agent, require_role
from app.core.config import get_settings
from app.core.security import AgentRole
from app.db.session import get_db
from app.models import Agent
from app.schemas.auth import AgentCreateRequest, AgentRead, LoginRequest, TokenResponse
from app.services.auth_service import authenticate_agent, create_agent

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    agent, token = authenticate_agent(db, payload.email, payload.password)
    settings = get_settings()
    return TokenResponse(
        access_token=token,
        expires_in_minutes=settings.access_token_expire_minutes,
        agent=AgentRead.model_validate(agent),
        ai_mode="openai" if settings.openai_enabled else "fallback",
    )


@router.get("/me", response_model=AgentRead)
def get_me(current_agent: Agent = Depends(get_current_agent)) -> AgentRead:
    return AgentRead.model_validate(current_agent)


@router.get("/agents", response_model=list[AgentRead])
def list_agents(
    db: Session = Depends(get_db),
    _: Agent = Depends(get_current_agent),
) -> list[AgentRead]:
    agents = list(db.scalars(select(Agent).where(Agent.is_active.is_(True)).order_by(Agent.name)).all())
    return [AgentRead.model_validate(a) for a in agents]


@router.post("/agents", response_model=AgentRead, status_code=status.HTTP_201_CREATED)
def register_agent(
    payload: AgentCreateRequest,
    db: Session = Depends(get_db),
    admin: Agent = Depends(require_role(AgentRole.ADMIN)),
) -> AgentRead:
    created = create_agent(db, payload, created_by=admin)
    return AgentRead.model_validate(created)
