"""Analytics response schemas built from real database aggregation."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel


class DistributionItem(BaseModel):
    label: str
    count: int
    percentage: float


class DailyVolumePoint(BaseModel):
    date: str
    total: int
    resolved: int
    escalated: int


class AgentPerformanceItem(BaseModel):
    agent_id: int
    agent_name: str
    department: str
    role: str
    assigned_active: int
    total_assigned: int
    resolved_count: int
    avg_resolution_time_minutes: Optional[float]


class AnalyticsOverviewResponse(BaseModel):
    total_tickets: int
    open_tickets: int
    pending_tickets: int
    in_progress_tickets: int
    resolved_tickets: int
    closed_tickets: int
    escalated_tickets: int
    avg_ai_confidence: float
    avg_resolution_time_minutes: Optional[float]
    resolution_rate: float
    escalation_rate: float
    total_documents: int
    total_chunks: int
    ai_mode: str
    embedding_mode: str
    sentiment_distribution: list[DistributionItem]
    priority_distribution: list[DistributionItem]
    category_distribution: list[DistributionItem]
    date_from: Optional[str] = None
    date_to: Optional[str] = None


class TicketAnalyticsResponse(BaseModel):
    volume_over_time: list[DailyVolumePoint]
    status_distribution: list[DistributionItem]
    category_distribution: list[DistributionItem]
    priority_distribution: list[DistributionItem]
    confidence_histogram: list[DistributionItem]
    frequently_reported_issues: list[DistributionItem]
    agent_performance: list[AgentPerformanceItem]
    ai_mode_breakdown: list[DistributionItem]


class EscalationAnalyticsResponse(BaseModel):
    total_escalated: int
    escalation_rate: float
    by_reason: list[DistributionItem]
    by_category: list[DistributionItem]
    by_priority: list[DistributionItem]
    low_confidence_count: int
    prompt_injection_flagged_count: int


class SentimentAnalyticsResponse(BaseModel):
    distribution: list[DistributionItem]
    by_category: dict[str, list[DistributionItem]]
    negative_urgent_count: int
    avg_confidence_by_sentiment: dict[str, float]
