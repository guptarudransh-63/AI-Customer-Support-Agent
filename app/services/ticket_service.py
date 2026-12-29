"""Ticket lifecycle, conversation persistence, approval workflow, and assignment service."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.core.exceptions import InvalidStateTransitionError, NotFoundError
from app.core.prompt_guard import scan_and_sanitize_untrusted
from app.db.base import utc_now
from app.models import (
    Agent,
    AuditLog,
    Customer,
    Message,
    ResolutionSummary,
    SupportTicket,
    TicketAssignment,
)
from app.schemas.ai import RAGDraftOutput
from app.schemas.common import ALLOWED_STATUS_TRANSITIONS, TicketStatus
from app.schemas.ticket import (
    TicketCreateRequest,
    TicketEscalateRequest,
    TicketMessageCreateRequest,
    TicketResolveRequest,
    TicketSummaryRead,
    TicketUpdateRequest,
)
from app.services.audit_service import record_audit
from app.services.classification_service import classify_ticket
from app.services.escalation_service import evaluate_escalation
from app.services.rag_service import generate_grounded_draft


def _generate_ticket_number(db: Session) -> str:
    year = datetime.now(timezone.utc).year
    max_id = db.scalar(select(func.max(SupportTicket.id))) or 0
    seq = max_id + 1
    while True:
        candidate = f"SUP-{year}-{seq:04d}"
        exists = db.scalar(select(SupportTicket.id).where(SupportTicket.ticket_number == candidate))
        if not exists:
            return candidate
        seq += 1


def _find_or_create_customer(
    db: Session,
    *,
    name: str,
    email: str,
    company: Optional[str] = None,
    tier: str = "standard",
    is_demo: bool = False,
) -> Customer:
    normalized = email.strip().lower()
    customer = db.scalar(select(Customer).where(Customer.email == normalized))
    if customer:
        return customer
    customer = Customer(
        name=name.strip(),
        email=normalized,
        company=company.strip() if company else None,
        tier=tier,
        is_demo=is_demo,
    )
    db.add(customer)
    db.flush()
    return customer


def _active_assignment(ticket: SupportTicket) -> Optional[TicketAssignment]:
    for a in ticket.assignments:
        if a.is_active:
            return a
    return None


def ticket_to_summary(ticket: SupportTicket) -> TicketSummaryRead:
    active = _active_assignment(ticket)
    return TicketSummaryRead(
        id=ticket.id,
        ticket_number=ticket.ticket_number,
        customer_id=ticket.customer_id,
        customer_name=ticket.customer.name,
        customer_email=ticket.customer.email,
        subject=ticket.subject,
        category=ticket.category,
        priority=ticket.priority,
        sentiment=ticket.sentiment,
        status=ticket.status,
        department=ticket.department,
        ai_confidence=ticket.ai_confidence,
        ai_mode=ticket.ai_mode,
        is_escalated=ticket.is_escalated,
        escalation_reason=ticket.escalation_reason,
        assigned_agent_id=active.agent_id if active else None,
        assigned_agent_name=active.agent.name if (active and active.agent) else None,
        prompt_injection_flagged=ticket.prompt_injection_flagged,
        is_demo=ticket.is_demo,
        created_at=ticket.created_at,
        updated_at=ticket.updated_at,
    )


def create_ticket(
    db: Session,
    payload: TicketCreateRequest,
    *,
    actor: Optional[Agent] = None,
    ip_address: Optional[str] = None,
    is_demo: bool = False,
) -> SupportTicket:
    """Create a support ticket, run AI classification, optional RAG draft, and escalation checks."""
    customer = _find_or_create_customer(
        db,
        name=payload.customer_name,
        email=str(payload.customer_email),
        company=payload.company,
        tier=payload.tier,
        is_demo=is_demo,
    )

    history_lines = [f"{turn.sender}: {turn.content}" for turn in payload.conversation_history]
    guard = scan_and_sanitize_untrusted(f"{payload.subject}\n{payload.message}")
    classification = classify_ticket(payload.subject, payload.message, history_lines)

    ticket = SupportTicket(
        ticket_number=_generate_ticket_number(db),
        customer_id=customer.id,
        subject=payload.subject.strip(),
        description=payload.message.strip(),
        category=classification.category.value,
        priority=classification.priority.value,
        sentiment=classification.sentiment.value,
        status=TicketStatus.NEW.value,
        department=classification.department,
        probable_root_cause=classification.probable_root_cause,
        suggested_steps=classification.suggested_troubleshooting_steps,
        attachments=[a.model_dump() for a in payload.attachments],
        ai_confidence=classification.classification_quality,
        llm_self_confidence=classification.llm_self_confidence,
        retrieval_score=0.0,
        grounding_score=0.0,
        classification_quality=classification.classification_quality,
        ai_mode=classification.ai_mode,
        prompt_injection_flagged=guard.is_suspicious,
        is_demo=is_demo,
    )
    db.add(ticket)
    db.flush()

    # Persist prior conversation history if provided
    for turn in payload.conversation_history:
        db.add(
            Message(
                ticket_id=ticket.id,
                sender_type="customer" if turn.sender == "customer" else turn.sender,
                sender_name=customer.name if turn.sender == "customer" else turn.sender.title(),
                content=turn.content.strip(),
                approval_status="not_applicable",
                is_internal=False,
                is_demo=is_demo,
            )
        )

    # Persist initial customer message
    db.add(
        Message(
            ticket_id=ticket.id,
            sender_type="customer",
            sender_id=customer.id,
            sender_name=customer.name,
            content=payload.message.strip(),
            approval_status="not_applicable",
            is_internal=False,
            is_demo=is_demo,
        )
    )

    record_audit(
        db,
        entity_type="ticket",
        entity_id=ticket.id,
        action="ticket_created",
        actor_type="agent" if actor else "customer",
        actor_id=actor.id if actor else customer.id,
        actor_email=actor.email if actor else customer.email,
        details={
            "ticket_number": ticket.ticket_number,
            "category": ticket.category,
            "priority": ticket.priority,
            "sentiment": ticket.sentiment,
            "ai_mode": ticket.ai_mode,
            "prompt_injection_flagged": guard.is_suspicious,
        },
        ip_address=ip_address,
    )

    if payload.auto_generate_draft:
        draft = generate_grounded_draft(
            db,
            customer_name=customer.name,
            subject=ticket.subject,
            message=ticket.description,
            category=ticket.category,
            priority=ticket.priority,
            sentiment=ticket.sentiment,
            probable_root_cause=ticket.probable_root_cause or "",
            suggested_steps=ticket.suggested_steps,
            classification_quality=ticket.classification_quality,
            conversation_history=history_lines,
        )
        _apply_draft_to_ticket(db, ticket, draft, actor=None, is_demo=is_demo)
    else:
        ticket.status = TicketStatus.OPEN.value

    db.commit()
    return get_ticket_detail(db, ticket.id)


def _apply_draft_to_ticket(
    db: Session,
    ticket: SupportTicket,
    draft: RAGDraftOutput,
    *,
    actor: Optional[Agent],
    is_demo: bool = False,
) -> Message:
    """Persist AI draft (never auto-sent) and update confidence & escalation fields."""
    ticket.ai_confidence = draft.confidence.final_confidence
    ticket.llm_self_confidence = draft.confidence.llm_self_confidence
    ticket.retrieval_score = draft.confidence.retrieval_score
    ticket.grounding_score = draft.confidence.grounding_score
    ticket.ai_mode = draft.ai_mode
    ticket.probable_root_cause = draft.root_cause
    ticket.suggested_steps = draft.troubleshooting_steps
    if draft.prompt_injection_detected:
        ticket.prompt_injection_flagged = True

    if draft.escalation.should_escalate:
        ticket.is_escalated = True
        ticket.escalation_reason = draft.escalation.reason
        ticket.escalation_summary = (
            draft.escalation.summary.model_dump() if draft.escalation.summary else None
        )
        if ticket.status not in {TicketStatus.RESOLVED.value, TicketStatus.CLOSED.value}:
            ticket.status = TicketStatus.ESCALATED.value
        record_audit(
            db,
            entity_type="ticket",
            entity_id=ticket.id,
            action="auto_escalated",
            actor_type="ai",
            details={
                "triggered_rules": draft.escalation.triggered_rules,
                "confidence": draft.confidence.final_confidence,
                "reason": draft.escalation.reason,
            },
        )
    elif ticket.status == TicketStatus.NEW.value:
        ticket.status = TicketStatus.OPEN.value

    # Human-in-the-loop guarantee: AI responses are ALWAYS persisted with approval_status="draft"
    draft_msg = Message(
        ticket_id=ticket.id,
        sender_type="ai_draft",
        sender_name="AI Support Assistant (Draft)",
        content=draft.suggested_response,
        approval_status="draft",
        sources=[s.model_dump() for s in draft.source_references],
        confidence_snapshot={
            **draft.confidence.model_dump(),
            "embedding_mode": draft.embedding_mode,
            "ai_mode": draft.ai_mode,
            "disclaimer": draft.disclaimer,
            "prompt_injection_detected": draft.prompt_injection_detected,
            "prompt_injection_flags": draft.prompt_injection_flags,
        },
        ai_mode=draft.ai_mode,
        is_internal=False,
        is_demo=is_demo,
    )
    db.add(draft_msg)
    db.flush()

    record_audit(
        db,
        entity_type="ticket",
        entity_id=ticket.id,
        action="ai_draft_generated",
        actor_type="agent" if actor else "ai",
        actor_id=actor.id if actor else None,
        actor_email=actor.email if actor else None,
        details={
            "message_id": draft_msg.id,
            "ai_mode": draft.ai_mode,
            "embedding_mode": draft.embedding_mode,
            "confidence": draft.confidence.final_confidence,
            "source_count": len(draft.source_references),
            "should_escalate": draft.escalation.should_escalate,
        },
    )
    return draft_msg


def list_tickets(
    db: Session,
    *,
    page: int = 1,
    page_size: int = 20,
    status: Optional[str] = None,
    priority: Optional[str] = None,
    category: Optional[str] = None,
    sentiment: Optional[str] = None,
    escalated: Optional[bool] = None,
    assigned_agent_id: Optional[int] = None,
    search: Optional[str] = None,
) -> tuple[list[SupportTicket], int]:
    """Filter, search, and paginate support tickets with joined customer & assignments."""
    base_query = select(SupportTicket).join(Customer)

    if status:
        base_query = base_query.where(SupportTicket.status == status)
    if priority:
        base_query = base_query.where(SupportTicket.priority == priority)
    if category:
        base_query = base_query.where(SupportTicket.category == category)
    if sentiment:
        base_query = base_query.where(SupportTicket.sentiment == sentiment)
    if escalated is not None:
        base_query = base_query.where(SupportTicket.is_escalated == escalated)
    if assigned_agent_id is not None:
        base_query = base_query.join(TicketAssignment).where(
            TicketAssignment.agent_id == assigned_agent_id,
            TicketAssignment.is_active.is_(True),
        )
    if search and search.strip():
        term = f"%{search.strip()}%"
        base_query = base_query.where(
            or_(
                SupportTicket.ticket_number.ilike(term),
                SupportTicket.subject.ilike(term),
                SupportTicket.description.ilike(term),
                Customer.name.ilike(term),
                Customer.email.ilike(term),
            )
        )

    total = db.scalar(select(func.count()).select_from(base_query.subquery())) or 0

    stmt = (
        base_query.options(
            joinedload(SupportTicket.customer),
            joinedload(SupportTicket.assignments).joinedload(TicketAssignment.agent),
        )
        .order_by(SupportTicket.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    items = list(db.scalars(stmt).unique().all())
    return items, int(total)


def get_ticket_detail(db: Session, ticket_id: int) -> SupportTicket:
    stmt = (
        select(SupportTicket)
        .options(
            joinedload(SupportTicket.customer),
            joinedload(SupportTicket.messages),
            joinedload(SupportTicket.assignments).joinedload(TicketAssignment.agent),
            joinedload(SupportTicket.resolution_summary),
        )
        .where(SupportTicket.id == ticket_id)
    )
    ticket = db.scalar(stmt)
    if not ticket:
        raise NotFoundError(f"Support ticket {ticket_id} not found.")
    return ticket


def get_ticket_audit_logs(db: Session, ticket_id: int) -> list[AuditLog]:
    stmt = (
        select(AuditLog)
        .where(AuditLog.entity_type == "ticket", AuditLog.entity_id == str(ticket_id))
        .order_by(AuditLog.created_at.desc())
        .limit(100)
    )
    return list(db.scalars(stmt).all())


def validate_status_transition(current_status: str, target_status: str) -> None:
    if current_status == target_status:
        return
    try:
        curr_enum = TicketStatus(current_status)
        tgt_enum = TicketStatus(target_status)
    except ValueError as exc:
        raise InvalidStateTransitionError(f"Unknown status value: {target_status}") from exc

    allowed = ALLOWED_STATUS_TRANSITIONS.get(curr_enum, set())
    if tgt_enum not in allowed:
        raise InvalidStateTransitionError(
            f"Cannot transition ticket from '{current_status}' to '{target_status}'.",
            details={"allowed_transitions": sorted(s.value for s in allowed)},
        )


def update_ticket(
    db: Session,
    ticket_id: int,
    payload: TicketUpdateRequest,
    *,
    actor: Agent,
) -> SupportTicket:
    ticket = get_ticket_detail(db, ticket_id)
    changes: dict[str, dict] = {}

    if payload.status is not None and payload.status.value != ticket.status:
        validate_status_transition(ticket.status, payload.status.value)
        changes["status"] = {"from": ticket.status, "to": payload.status.value}
        ticket.status = payload.status.value
        if payload.status == TicketStatus.RESOLVED and not ticket.resolved_at:
            ticket.resolved_at = utc_now()
        elif payload.status == TicketStatus.CLOSED and not ticket.closed_at:
            ticket.closed_at = utc_now()

    if payload.priority is not None and payload.priority.value != ticket.priority:
        changes["priority"] = {"from": ticket.priority, "to": payload.priority.value}
        ticket.priority = payload.priority.value

    if payload.category is not None and payload.category.value != ticket.category:
        changes["category"] = {"from": ticket.category, "to": payload.category.value}
        ticket.category = payload.category.value

    if payload.department is not None and payload.department.strip() != ticket.department:
        changes["department"] = {"from": ticket.department, "to": payload.department.strip()}
        ticket.department = payload.department.strip()

    if payload.assigned_agent_id is not None:
        assignee = db.get(Agent, payload.assigned_agent_id)
        if not assignee:
            raise NotFoundError(f"Agent {payload.assigned_agent_id} not found.")
        for existing in ticket.assignments:
            if existing.is_active:
                existing.is_active = False
                existing.unassigned_at = utc_now()
        db.add(
            TicketAssignment(
                ticket_id=ticket.id,
                agent_id=assignee.id,
                assigned_by_agent_id=actor.id,
                is_active=True,
                note=payload.assignment_note,
            )
        )
        changes["assigned_agent"] = {"to_id": assignee.id, "to_name": assignee.name}

    if changes:
        record_audit(
            db,
            entity_type="ticket",
            entity_id=ticket.id,
            action="ticket_updated",
            actor_type="agent",
            actor_id=actor.id,
            actor_email=actor.email,
            details=changes,
        )
        db.commit()
    return get_ticket_detail(db, ticket.id)


def add_message(
    db: Session,
    ticket_id: int,
    payload: TicketMessageCreateRequest,
    *,
    actor: Agent,
) -> Message:
    """Append customer reply, internal note, or human-approved outgoing agent reply."""
    ticket = get_ticket_detail(db, ticket_id)
    now = utc_now()

    is_internal = payload.is_internal or payload.sender_type == "internal_note"
    sender_type = "internal_note" if is_internal else payload.sender_type

    if payload.approve_draft_id is not None:
        draft = db.get(Message, payload.approve_draft_id)
        if not draft or draft.ticket_id != ticket.id:
            raise NotFoundError(f"AI draft message {payload.approve_draft_id} not found on this ticket.")
        draft.approval_status = "approved"
        draft.approved_by_agent_id = actor.id
        draft.approved_at = now
        if not payload.send_approved:
            draft.content = payload.content.strip()
            record_audit(
                db,
                entity_type="ticket",
                entity_id=ticket.id,
                action="draft_approved",
                actor_type="agent",
                actor_id=actor.id,
                actor_email=actor.email,
                details={"draft_id": draft.id},
            )
            db.commit()
            db.refresh(draft)
            return draft
        # When sending the approved draft, mark the draft superseded/sent and save final agent message
        draft.approval_status = "sent"
        draft.approved_by_agent_id = actor.id
        draft.approved_at = now

    msg = Message(
        ticket_id=ticket.id,
        sender_type=sender_type,
        sender_id=actor.id if sender_type in {"agent", "internal_note"} else ticket.customer_id,
        sender_name=payload.sender_name
        or (actor.name if sender_type in {"agent", "internal_note"} else ticket.customer.name),
        content=payload.content.strip(),
        approval_status="sent" if sender_type == "agent" else "not_applicable",
        approved_by_agent_id=actor.id if sender_type == "agent" else None,
        approved_at=now if sender_type == "agent" else None,
        is_internal=is_internal,
    )
    db.add(msg)

    if sender_type == "agent":
        if not ticket.first_response_at:
            ticket.first_response_at = now
        if ticket.status in {TicketStatus.NEW.value, TicketStatus.OPEN.value, TicketStatus.ESCALATED.value}:
            ticket.status = TicketStatus.WAITING_FOR_CUSTOMER.value
    elif sender_type == "customer" and ticket.status == TicketStatus.WAITING_FOR_CUSTOMER.value:
        ticket.status = TicketStatus.OPEN.value

    db.flush()
    action = (
        "approved_draft_sent"
        if payload.approve_draft_id is not None
        else ("internal_note_added" if is_internal else f"{sender_type}_message_added")
    )
    record_audit(
        db,
        entity_type="ticket",
        entity_id=ticket.id,
        action=action,
        actor_type="agent",
        actor_id=actor.id,
        actor_email=actor.email,
        details={"message_id": msg.id, "approved_draft_id": payload.approve_draft_id},
    )
    db.commit()
    db.refresh(msg)
    return msg


def regenerate_draft(
    db: Session,
    ticket_id: int,
    *,
    actor: Agent,
    top_k: Optional[int] = None,
    agent_guidance: Optional[str] = None,
) -> tuple[SupportTicket, RAGDraftOutput]:
    """Generate a fresh grounded AI draft (always held for human approval)."""
    ticket = get_ticket_detail(db, ticket_id)
    history = [
        f"{m.sender_type}: {m.content}"
        for m in ticket.messages
        if not m.is_internal and m.sender_type in {"customer", "agent"}
    ]
    draft = generate_grounded_draft(
        db,
        customer_name=ticket.customer.name,
        subject=ticket.subject,
        message=ticket.description,
        category=ticket.category,
        priority=ticket.priority,
        sentiment=ticket.sentiment,
        probable_root_cause=ticket.probable_root_cause or "",
        suggested_steps=ticket.suggested_steps,
        classification_quality=ticket.classification_quality,
        conversation_history=history,
        top_k=top_k,
        agent_guidance=agent_guidance,
    )
    _apply_draft_to_ticket(db, ticket, draft, actor=actor)
    db.commit()
    return get_ticket_detail(db, ticket.id), draft


def escalate_ticket(
    db: Session,
    ticket_id: int,
    payload: TicketEscalateRequest,
    *,
    actor: Agent,
) -> SupportTicket:
    ticket = get_ticket_detail(db, ticket_id)
    validate_status_transition(ticket.status, TicketStatus.ESCALATED.value)

    ticket.is_escalated = True
    ticket.status = TicketStatus.ESCALATED.value
    ticket.escalation_reason = payload.reason.strip()
    existing_summary = dict(ticket.escalation_summary or {})
    existing_summary.update(
        {
            "customer_problem": f"{ticket.subject}: {ticket.description[:400]}",
            "ticket_category": ticket.category,
            "priority": ticket.priority,
            "root_cause": ticket.probable_root_cause or "Pending specialist investigation.",
            "escalation_reason": payload.reason.strip(),
            "recommended_human_action": payload.recommended_action
            or existing_summary.get("recommended_human_action")
            or "Specialist review and direct customer outreach.",
            "triggered_rules": list(
                dict.fromkeys([*(existing_summary.get("triggered_rules") or []), "manual_escalation"])
            ),
            "actions_already_attempted": existing_summary.get("actions_already_attempted")
            or [f"Escalated manually by {actor.name}."],
            "retrieved_documentation": existing_summary.get("retrieved_documentation") or [],
            "missing_information": existing_summary.get("missing_information")
            or ["Manual investigation required."],
        }
    )
    ticket.escalation_summary = existing_summary

    if payload.assign_agent_id is not None:
        assignee = db.get(Agent, payload.assign_agent_id)
        if not assignee:
            raise NotFoundError(f"Agent {payload.assign_agent_id} not found.")
        for existing in ticket.assignments:
            if existing.is_active:
                existing.is_active = False
                existing.unassigned_at = utc_now()
        db.add(
            TicketAssignment(
                ticket_id=ticket.id,
                agent_id=assignee.id,
                assigned_by_agent_id=actor.id,
                is_active=True,
                note=f"Escalated: {payload.reason[:200]}",
            )
        )

    record_audit(
        db,
        entity_type="ticket",
        entity_id=ticket.id,
        action="manual_escalated",
        actor_type="agent",
        actor_id=actor.id,
        actor_email=actor.email,
        details={"reason": payload.reason, "assigned_agent_id": payload.assign_agent_id},
    )
    db.commit()
    return get_ticket_detail(db, ticket.id)


def resolve_ticket(
    db: Session,
    ticket_id: int,
    payload: TicketResolveRequest,
    *,
    actor: Agent,
) -> SupportTicket:
    ticket = get_ticket_detail(db, ticket_id)
    target_status = TicketStatus.CLOSED.value if payload.close_immediately else TicketStatus.RESOLVED.value
    validate_status_transition(ticket.status, target_status)

    now = utc_now()
    created = ticket.created_at
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    resolution_minutes = round(max(0.1, (now - created).total_seconds() / 60.0), 2)

    ticket.status = target_status
    ticket.resolved_at = ticket.resolved_at or now
    if payload.close_immediately:
        ticket.closed_at = now

    if ticket.resolution_summary:
        rs = ticket.resolution_summary
        rs.summary = payload.summary.strip()
        rs.root_cause = payload.root_cause or ticket.probable_root_cause
        rs.resolution_action = payload.resolution_action
        rs.customer_confirmed = payload.customer_confirmed
        rs.resolved_by_agent_id = actor.id
        rs.resolution_time_minutes = resolution_minutes
    else:
        db.add(
            ResolutionSummary(
                ticket_id=ticket.id,
                resolved_by_agent_id=actor.id,
                summary=payload.summary.strip(),
                root_cause=payload.root_cause or ticket.probable_root_cause,
                resolution_action=payload.resolution_action,
                customer_confirmed=payload.customer_confirmed,
                resolution_time_minutes=resolution_minutes,
            )
        )

    record_audit(
        db,
        entity_type="ticket",
        entity_id=ticket.id,
        action="ticket_resolved",
        actor_type="agent",
        actor_id=actor.id,
        actor_email=actor.email,
        details={
            "status": target_status,
            "resolution_time_minutes": resolution_minutes,
            "customer_confirmed": payload.customer_confirmed,
        },
    )
    db.commit()
    return get_ticket_detail(db, ticket.id)
