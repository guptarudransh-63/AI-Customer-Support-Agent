"""Versioned REST API endpoints for database-backed analytics, audit logs, and CSV export."""

from __future__ import annotations

import csv
import io
from typing import Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_agent
from app.db.session import get_db
from app.models import Agent, AuditLog
from app.schemas.analytics import (
    AnalyticsOverviewResponse,
    EscalationAnalyticsResponse,
    SentimentAnalyticsResponse,
    TicketAnalyticsResponse,
)
from app.schemas.ticket import AuditLogRead
from app.services import analytics_service, ticket_service

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get("/overview", response_model=AnalyticsOverviewResponse)
def analytics_overview(
    date_from: Optional[str] = Query(default=None),
    date_to: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    _: Agent = Depends(get_current_agent),
) -> AnalyticsOverviewResponse:
    return analytics_service.get_overview_analytics(db, date_from=date_from, date_to=date_to)


@router.get("/tickets", response_model=TicketAnalyticsResponse)
def analytics_tickets(
    date_from: Optional[str] = Query(default=None),
    date_to: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    _: Agent = Depends(get_current_agent),
) -> TicketAnalyticsResponse:
    return analytics_service.get_ticket_analytics(db, date_from=date_from, date_to=date_to)


@router.get("/escalations", response_model=EscalationAnalyticsResponse)
def analytics_escalations(
    date_from: Optional[str] = Query(default=None),
    date_to: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    _: Agent = Depends(get_current_agent),
) -> EscalationAnalyticsResponse:
    return analytics_service.get_escalation_analytics(db, date_from=date_from, date_to=date_to)


@router.get("/sentiment", response_model=SentimentAnalyticsResponse)
def analytics_sentiment(
    date_from: Optional[str] = Query(default=None),
    date_to: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    _: Agent = Depends(get_current_agent),
) -> SentimentAnalyticsResponse:
    return analytics_service.get_sentiment_analytics(db, date_from=date_from, date_to=date_to)


@router.get("/audit-logs", response_model=list[AuditLogRead])
def list_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    action: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    _: Agent = Depends(get_current_agent),
) -> list[AuditLogRead]:
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    rows = list(db.scalars(stmt).all())
    return [AuditLogRead.model_validate(r) for r in rows]


@router.get("/export-tickets")
def export_tickets_csv(
    db: Session = Depends(get_db),
    _: Agent = Depends(get_current_agent),
):
    items, _ = ticket_service.list_tickets(db, page=1, page_size=1000)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "ticket_number",
            "customer_name",
            "customer_email",
            "subject",
            "category",
            "priority",
            "sentiment",
            "status",
            "department",
            "ai_confidence",
            "ai_mode",
            "is_escalated",
            "escalation_reason",
            "assigned_agent",
            "is_demo",
            "created_at",
        ]
    )
    for t in items:
        s = ticket_service.ticket_to_summary(t)
        writer.writerow(
            [
                s.ticket_number,
                s.customer_name,
                s.customer_email,
                s.subject,
                s.category,
                s.priority,
                s.sentiment,
                s.status,
                s.department,
                s.ai_confidence,
                s.ai_mode,
                s.is_escalated,
                s.escalation_reason or "",
                s.assigned_agent_name or "",
                s.is_demo,
                s.created_at.isoformat(),
            ]
        )
    buffer.seek(0)
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=support_tickets_report.csv"},
    )
