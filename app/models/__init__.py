"""SQLAlchemy 2.0 ORM models for the AI Customer Support Agent platform."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, utc_now


class Customer(TimestampMixin, Base):
    """Customer profile linked to one or more support tickets."""

    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    external_id: Mapped[Optional[str]] = mapped_column(String(64), unique=True, nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    company: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    tier: Mapped[str] = mapped_column(String(32), default="standard", nullable=False, index=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)

    tickets: Mapped[list["SupportTicket"]] = relationship(
        back_populates="customer",
        cascade="all, delete-orphan",
    )


class Agent(TimestampMixin, Base):
    """Authenticated support staff account with role-based permissions."""

    __tablename__ = "agents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="agent", nullable=False, index=True)
    department: Mapped[str] = mapped_column(String(80), default="General Support", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    assignments: Mapped[list["TicketAssignment"]] = relationship(
        back_populates="agent",
        foreign_keys="TicketAssignment.agent_id",
    )
    resolved_summaries: Mapped[list["ResolutionSummary"]] = relationship(
        back_populates="resolved_by_agent",
    )


class SupportTicket(TimestampMixin, Base):
    """Core customer support ticket with AI diagnosis, confidence, and lifecycle tracking."""

    __tablename__ = "support_tickets"
    __table_args__ = (
        Index("ix_tickets_status_priority", "status", "priority"),
        Index("ix_tickets_category_created", "category", "created_at"),
        Index("ix_tickets_escalated_status", "is_escalated", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticket_number: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)

    category: Mapped[str] = mapped_column(String(64), default="General", nullable=False, index=True)
    priority: Mapped[str] = mapped_column(String(32), default="Medium", nullable=False, index=True)
    sentiment: Mapped[str] = mapped_column(String(32), default="Neutral", nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(40), default="New", nullable=False, index=True)
    department: Mapped[str] = mapped_column(String(80), default="General Support", nullable=False)

    probable_root_cause: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    suggested_steps: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    attachments: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)

    # Confidence & AI mode transparency
    ai_confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False, index=True)
    llm_self_confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    retrieval_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    grounding_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    classification_quality: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    ai_mode: Mapped[str] = mapped_column(String(32), default="fallback", nullable=False)

    # Escalation & safety
    is_escalated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    escalation_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    escalation_summary: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    prompt_injection_flagged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Lifecycle timestamps
    first_response_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)

    customer: Mapped["Customer"] = relationship(back_populates="tickets")
    messages: Mapped[list["Message"]] = relationship(
        back_populates="ticket",
        cascade="all, delete-orphan",
        order_by="Message.created_at",
    )
    assignments: Mapped[list["TicketAssignment"]] = relationship(
        back_populates="ticket",
        cascade="all, delete-orphan",
        order_by="TicketAssignment.assigned_at.desc()",
    )
    resolution_summary: Mapped[Optional["ResolutionSummary"]] = relationship(
        back_populates="ticket",
        cascade="all, delete-orphan",
        uselist=False,
    )


class Message(TimestampMixin, Base):
    """Conversation message, AI draft, approved reply, or internal agent note."""

    __tablename__ = "messages"
    __table_args__ = (
        Index("ix_messages_ticket_created", "ticket_id", "created_at"),
        Index("ix_messages_approval_status", "approval_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticket_id: Mapped[int] = mapped_column(
        ForeignKey("support_tickets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sender_type: Mapped[str] = mapped_column(String(32), nullable=False)  # customer|ai_draft|agent|internal_note|system
    sender_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    sender_name: Mapped[str] = mapped_column(String(160), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)

    approval_status: Mapped[str] = mapped_column(
        String(32), default="not_applicable", nullable=False
    )  # not_applicable|draft|approved|sent|rejected
    approved_by_agent_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("agents.id", ondelete="SET NULL"),
        nullable=True,
    )
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    sources: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    confidence_snapshot: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    ai_mode: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    is_internal: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    ticket: Mapped["SupportTicket"] = relationship(back_populates="messages")


class KnowledgeDocument(TimestampMixin, Base):
    """Uploaded or seeded knowledge-base document metadata."""

    __tablename__ = "knowledge_documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    doc_uid: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_type: Mapped[str] = mapped_column(String(16), nullable=False, index=True)  # pdf|txt|md
    content_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    file_size_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    source: Mapped[str] = mapped_column(String(255), default="upload", nullable=False)
    category: Mapped[str] = mapped_column(String(64), default="General", nullable=False, index=True)
    page_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="indexed", nullable=False, index=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    embedding_mode: Mapped[str] = mapped_column(String(32), default="local_deterministic", nullable=False)
    stored_path: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    uploaded_by_agent_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("agents.id", ondelete="SET NULL"),
        nullable=True,
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)

    chunks: Mapped[list["DocumentChunkMetadata"]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        order_by="DocumentChunkMetadata.chunk_index",
    )


class DocumentChunkMetadata(Base):
    """Per-chunk metadata mirroring ChromaDB vector entries."""

    __tablename__ = "document_chunk_metadata"
    __table_args__ = (
        UniqueConstraint("document_id", "chunk_index", name="uq_doc_chunk_index"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    chunk_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    page_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_preview: Mapped[str] = mapped_column(String(300), nullable=False)
    token_estimate: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    char_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    embedding_mode: Mapped[str] = mapped_column(String(32), default="local_deterministic", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    document: Mapped["KnowledgeDocument"] = relationship(back_populates="chunks")


class TicketAssignment(Base):
    """Historical and active agent assignments for a support ticket."""

    __tablename__ = "ticket_assignments"
    __table_args__ = (
        Index("ix_assignments_ticket_active", "ticket_id", "is_active"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticket_id: Mapped[int] = mapped_column(
        ForeignKey("support_tickets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    assigned_by_agent_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("agents.id", ondelete="SET NULL"),
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    note: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    unassigned_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    ticket: Mapped["SupportTicket"] = relationship(back_populates="assignments")
    agent: Mapped["Agent"] = relationship(back_populates="assignments", foreign_keys=[agent_id])


class ResolutionSummary(TimestampMixin, Base):
    """Structured final resolution record for a resolved or closed ticket."""

    __tablename__ = "resolution_summaries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticket_id: Mapped[int] = mapped_column(
        ForeignKey("support_tickets.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    resolved_by_agent_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("agents.id", ondelete="SET NULL"),
        nullable=True,
    )
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    root_cause: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    resolution_action: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    customer_confirmed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    resolution_time_minutes: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    ticket: Mapped["SupportTicket"] = relationship(back_populates="resolution_summary")
    resolved_by_agent: Mapped[Optional["Agent"]] = relationship(back_populates="resolved_summaries")


class AuditLog(Base):
    """Immutable audit log capturing important status changes, approvals, and security events."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_entity", "entity_type", "entity_id"),
        Index("ix_audit_created", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    actor_type: Mapped[str] = mapped_column(String(32), nullable=False)  # agent|system|ai|customer
    actor_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    actor_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    ip_address: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
