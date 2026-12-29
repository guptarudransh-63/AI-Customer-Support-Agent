"""Versioned REST API endpoints for ticket intake, lifecycle, drafts, and human approval."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_agent, get_optional_agent, require_role
from app.core.config import get_settings
from app.core.exceptions import AuthenticationError
from app.core.security import AgentRole
from app.db.session import get_db
from app.models import Agent
from app.schemas.common import PaginatedResponse
from app.schemas.ticket import (
    AuditLogRead,
    CustomerRead,
    MessageRead,
    GenerateResponseRequest,
    ResolutionSummaryRead,
    TicketAssignmentRead,
    TicketCreateRequest,
    TicketDetailRead,
    TicketEscalateRequest,
    TicketMessageCreateRequest,
    TicketResolveRequest,
    TicketSummaryRead,
    TicketUpdateRequest,
)
from app.services import ticket_service
from app.utils.pagination import compute_pagination

router = APIRouter(prefix="/tickets", tags=["Tickets"])


def _build_detail_response(db: Session, ticket) -> TicketDetailRead:
    audit_logs = ticket_service.get_ticket_audit_logs(db, ticket.id)
    assignments = [
        TicketAssignmentRead(
            id=a.id,
            ticket_id=a.ticket_id,
            agent_id=a.agent_id,
            agent_name=a.agent.name if a.agent else None,
            assigned_by_agent_id=a.assigned_by_agent_id,
            is_active=a.is_active,
            note=a.note,
            assigned_at=a.assigned_at,
            unassigned_at=a.unassigned_at,
        )
        for a in ticket.assignments
    ]
    return TicketDetailRead(
        id=ticket.id,
        ticket_number=ticket.ticket_number,
        customer=CustomerRead.model_validate(ticket.customer),
        subject=ticket.subject,
        description=ticket.description,
        category=ticket.category,
        priority=ticket.priority,
        sentiment=ticket.sentiment,
        status=ticket.status,
        department=ticket.department,
        probable_root_cause=ticket.probable_root_cause,
        suggested_steps=ticket.suggested_steps or [],
        attachments=ticket.attachments or [],
        ai_confidence=ticket.ai_confidence,
        llm_self_confidence=ticket.llm_self_confidence,
        retrieval_score=ticket.retrieval_score,
        grounding_score=ticket.grounding_score,
        classification_quality=ticket.classification_quality,
        ai_mode=ticket.ai_mode,
        is_escalated=ticket.is_escalated,
        escalation_reason=ticket.escalation_reason,
        escalation_summary=ticket.escalation_summary,
        prompt_injection_flagged=ticket.prompt_injection_flagged,
        first_response_at=ticket.first_response_at,
        resolved_at=ticket.resolved_at,
        closed_at=ticket.closed_at,
        is_demo=ticket.is_demo,
        created_at=ticket.created_at,
        updated_at=ticket.updated_at,
        messages=[MessageRead.model_validate(m) for m in ticket.messages],
        assignments=assignments,
        resolution_summary=(
            ResolutionSummaryRead.model_validate(ticket.resolution_summary)
            if ticket.resolution_summary
            else None
        ),
        audit_logs=[AuditLogRead.model_validate(l) for l in audit_logs],
    )


@router.post("/", response_model=TicketDetailRead, status_code=status.HTTP_201_CREATED)
def create_ticket_endpoint(
    payload: TicketCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_agent: Optional[Agent] = Depends(get_optional_agent),
) -> TicketDetailRead:
    settings = get_settings()
    if not settings.allow_public_ticket_submission and current_agent is None:
        raise AuthenticationError("Authentication required to submit tickets.")
    client_ip = request.client.host if request.client else None
    ticket = ticket_service.create_ticket(
        db,
        payload,
        actor=current_agent,
        ip_address=client_ip,
    )
    return _build_detail_response(db, ticket)


@router.get("/", response_model=PaginatedResponse[TicketSummaryRead])
def list_tickets_endpoint(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    priority: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    sentiment: Optional[str] = Query(default=None),
    escalated: Optional[bool] = Query(default=None),
    assigned_agent_id: Optional[int] = Query(default=None),
    search: Optional[str] = Query(default=None, max_length=200),
    db: Session = Depends(get_db),
    _: Agent = Depends(get_current_agent),
) -> PaginatedResponse[TicketSummaryRead]:
    items, total = ticket_service.list_tickets(
        db,
        page=page,
        page_size=page_size,
        status=status_filter,
        priority=priority,
        category=category,
        sentiment=sentiment,
        escalated=escalated,
        assigned_agent_id=assigned_agent_id,
        search=search,
    )
    meta = compute_pagination(total, page, page_size)
    return PaginatedResponse[TicketSummaryRead](
        items=[ticket_service.ticket_to_summary(t) for t in items],
        **meta,
    )


@router.get("/{ticket_id}", response_model=TicketDetailRead)
def get_ticket_endpoint(
    ticket_id: int,
    db: Session = Depends(get_db),
    _: Agent = Depends(get_current_agent),
) -> TicketDetailRead:
    ticket = ticket_service.get_ticket_detail(db, ticket_id)
    return _build_detail_response(db, ticket)


@router.patch("/{ticket_id}", response_model=TicketDetailRead)
def update_ticket_endpoint(
    ticket_id: int,
    payload: TicketUpdateRequest,
    db: Session = Depends(get_db),
    agent: Agent = Depends(require_role(AgentRole.AGENT)),
) -> TicketDetailRead:
    ticket = ticket_service.update_ticket(db, ticket_id, payload, actor=agent)
    return _build_detail_response(db, ticket)


@router.post("/{ticket_id}/messages", response_model=MessageRead, status_code=status.HTTP_201_CREATED)
def add_message_endpoint(
    ticket_id: int,
    payload: TicketMessageCreateRequest,
    db: Session = Depends(get_db),
    agent: Agent = Depends(require_role(AgentRole.AGENT)),
) -> MessageRead:
    message = ticket_service.add_message(db, ticket_id, payload, actor=agent)
    return MessageRead.model_validate(message)


@router.post("/{ticket_id}/generate-response", response_model=TicketDetailRead)
def generate_response_endpoint(
    ticket_id: int,
    payload: GenerateResponseRequest,
    db: Session = Depends(get_db),
    agent: Agent = Depends(require_role(AgentRole.AGENT)),
) -> TicketDetailRead:
    ticket, _ = ticket_service.regenerate_draft(
        db,
        ticket_id,
        actor=agent,
        top_k=payload.top_k,
        agent_guidance=payload.agent_guidance,
    )
    return _build_detail_response(db, ticket)


@router.post("/{ticket_id}/resolve", response_model=TicketDetailRead)
def resolve_ticket_endpoint(
    ticket_id: int,
    payload: TicketResolveRequest,
    db: Session = Depends(get_db),
    agent: Agent = Depends(require_role(AgentRole.AGENT)),
) -> TicketDetailRead:
    ticket = ticket_service.resolve_ticket(db, ticket_id, payload, actor=agent)
    return _build_detail_response(db, ticket)


@router.post("/{ticket_id}/escalate", response_model=TicketDetailRead)
def escalate_ticket_endpoint(
    ticket_id: int,
    payload: TicketEscalateRequest,
    db: Session = Depends(get_db),
    agent: Agent = Depends(require_role(AgentRole.AGENT)),
) -> TicketDetailRead:
    ticket = ticket_service.escalate_ticket(db, ticket_id, payload, actor=agent)
    return _build_detail_response(db, ticket)
