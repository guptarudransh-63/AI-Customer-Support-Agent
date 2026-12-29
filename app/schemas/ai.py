"""Structured AI classification, RAG grounding, confidence, and escalation schemas."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field

from app.schemas.common import TicketCategory, TicketPriority, TicketSentiment


class TicketClassificationOutput(BaseModel):
    """Strict validated output produced by LLM or deterministic fallback classifier."""

    category: TicketCategory
    priority: TicketPriority
    sentiment: TicketSentiment
    department: str
    probable_root_cause: str = Field(min_length=3, max_length=1000)
    suggested_troubleshooting_steps: list[str] = Field(default_factory=list, max_length=8)
    llm_self_confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    classification_quality: float = Field(ge=0.0, le=1.0)
    ai_mode: str = Field(default="fallback")  # openai | fallback
    reasoning_notes: Optional[str] = None


class SourceCitation(BaseModel):
    document_id: int
    doc_uid: str
    document_title: str
    filename: str
    chunk_id: str
    page_number: Optional[int] = None
    relevance_score: float = Field(ge=0.0, le=1.0)
    excerpt: str
    source: str = "upload"


class ConfidenceBreakdown(BaseModel):
    final_confidence: float = Field(ge=0.0, le=1.0)
    retrieval_score: float = Field(ge=0.0, le=1.0)
    grounding_score: float = Field(ge=0.0, le=1.0)
    classification_quality: float = Field(ge=0.0, le=1.0)
    llm_self_confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    threshold: float = Field(ge=0.0, le=1.0)
    top_chunk_score: float = Field(ge=0.0, le=1.0)
    retrieved_chunk_count: int = Field(ge=0)
    grounding_notes: str


class EscalationSummary(BaseModel):
    customer_problem: str
    ticket_category: str
    priority: str
    root_cause: str
    actions_already_attempted: list[str] = Field(default_factory=list)
    retrieved_documentation: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    escalation_reason: str
    triggered_rules: list[str] = Field(default_factory=list)
    recommended_human_action: str


class EscalationDecision(BaseModel):
    should_escalate: bool
    triggered_rules: list[str] = Field(default_factory=list)
    reason: Optional[str] = None
    summary: Optional[EscalationSummary] = None


class RAGDraftOutput(BaseModel):
    """Structured customer-facing draft response (always held for human approval)."""

    suggested_response: str = Field(min_length=10)
    root_cause: str
    troubleshooting_steps: list[str] = Field(default_factory=list)
    source_references: list[SourceCitation] = Field(default_factory=list)
    confidence: ConfidenceBreakdown
    escalation: EscalationDecision
    ai_mode: str = "fallback"  # openai | fallback
    embedding_mode: str = "local_deterministic"
    prompt_injection_detected: bool = False
    prompt_injection_flags: list[str] = Field(default_factory=list)
    disclaimer: Optional[str] = None
    raw_meta: dict[str, Any] = Field(default_factory=dict)
