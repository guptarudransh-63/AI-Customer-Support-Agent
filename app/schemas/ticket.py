"""Ticket, customer, message, assignment, and resolution Pydantic schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.schemas.common import TicketCategory, TicketPriority, TicketSentiment, TicketStatus


class AttachmentMeta(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    content_type: Optional[str] = Field(default="application/octet-stream", max_length=120)
    size_bytes: Optional[int] = Field(default=0, ge=0)
    url: Optional[str] = Field(default=None, max_length=500)


class ConversationTurn(BaseModel):
    sender: str = Field(default="customer", pattern=r"^(customer|agent|system)$")
    content: str = Field(min_length=1, max_length=5000)


class TicketCreateRequest(BaseModel):
    customer_name: str = Field(min_length=2, max_length=160)
    customer_email: EmailStr
    company: Optional[str] = Field(default=None, max_length=160)
    tier: str = Field(default="standard", pattern=r"^(standard|growth|enterprise)$")
    subject: str = Field(min_length=3, max_length=255)
    message: str = Field(min_length=5, max_length=10000)
    attachments: list[AttachmentMeta] = Field(default_factory=list, max_length=10)
    conversation_history: list[ConversationTurn] = Field(default_factory=list, max_length=30)
    auto_generate_draft: bool = True


class TicketUpdateRequest(BaseModel):
    status: Optional[TicketStatus] = None
    priority: Optional[TicketPriority] = None
    category: Optional[TicketCategory] = None
    department: Optional[str] = Field(default=None, max_length=80)
    assigned_agent_id: Optional[int] = None
    assignment_note: Optional[str] = Field(default=None, max_length=500)


class TicketMessageCreateRequest(BaseModel):
    content: str = Field(min_length=1, max_length=10000)
    sender_type: str = Field(default="agent", pattern=r"^(customer|agent|internal_note)$")
    sender_name: Optional[str] = Field(default=None, max_length=160)
    is_internal: bool = False
    approve_draft_id: Optional[int] = None
    send_approved: bool = True


class GenerateResponseRequest(BaseModel):
    top_k: Optional[int] = Field(default=None, ge=1, le=20)
    regenerate: bool = True
    agent_guidance: Optional[str] = Field(default=None, max_length=1000)


class TicketEscalateRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)
    recommended_action: Optional[str] = Field(default=None, max_length=1000)
    assign_agent_id: Optional[int] = None


class TicketResolveRequest(BaseModel):
    summary: str = Field(min_length=5, max_length=2000)
    root_cause: Optional[str] = Field(default=None, max_length=1000)
    resolution_action: Optional[str] = Field(default=None, max_length=1000)
    customer_confirmed: bool = False
    close_immediately: bool = False


class CustomerRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: str
    company: Optional[str]
    tier: str
    is_demo: bool


class MessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ticket_id: int
    sender_type: str
    sender_id: Optional[int]
    sender_name: str
    content: str
    approval_status: str
    approved_by_agent_id: Optional[int]
    approved_at: Optional[datetime]
    sources: list[dict[str, Any]]
    confidence_snapshot: Optional[dict[str, Any]]
    ai_mode: Optional[str]
    is_internal: bool
    is_demo: bool
    created_at: datetime


class TicketAssignmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ticket_id: int
    agent_id: int
    agent_name: Optional[str] = None
    assigned_by_agent_id: Optional[int]
    is_active: bool
    note: Optional[str]
    assigned_at: datetime
    unassigned_at: Optional[datetime]


class ResolutionSummaryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ticket_id: int
    resolved_by_agent_id: Optional[int]
    summary: str
    root_cause: Optional[str]
    resolution_action: Optional[str]
    customer_confirmed: bool
    resolution_time_minutes: Optional[float]
    created_at: datetime


class AuditLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    entity_type: str
    entity_id: str
    action: str
    actor_type: str
    actor_id: Optional[str]
    actor_email: Optional[str]
    details: dict[str, Any]
    created_at: datetime


class TicketSummaryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ticket_number: str
    customer_id: int
    customer_name: str
    customer_email: str
    subject: str
    category: str
    priority: str
    sentiment: str
    status: str
    department: str
    ai_confidence: float
    ai_mode: str
    is_escalated: bool
    escalation_reason: Optional[str]
    assigned_agent_id: Optional[int] = None
    assigned_agent_name: Optional[str] = None
    prompt_injection_flagged: bool
    is_demo: bool
    created_at: datetime
    updated_at: datetime


class TicketDetailRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ticket_number: str
    customer: CustomerRead
    subject: str
    description: str
    category: str
    priority: str
    sentiment: str
    status: str
    department: str
    probable_root_cause: Optional[str]
    suggested_steps: list[str]
    attachments: list[dict[str, Any]]
    ai_confidence: float
    llm_self_confidence: Optional[float]
    retrieval_score: float
    grounding_score: float
    classification_quality: float
    ai_mode: str
    is_escalated: bool
    escalation_reason: Optional[str]
    escalation_summary: Optional[dict[str, Any]]
    prompt_injection_flagged: bool
    first_response_at: Optional[datetime]
    resolved_at: Optional[datetime]
    closed_at: Optional[datetime]
    is_demo: bool
    created_at: datetime
    updated_at: datetime
    messages: list[MessageRead] = Field(default_factory=list)
    assignments: list[TicketAssignmentRead] = Field(default_factory=list)
    resolution_summary: Optional[ResolutionSummaryRead] = None
    audit_logs: list[AuditLogRead] = Field(default_factory=list)
