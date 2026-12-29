"""Database-backed operational analytics aggregation service."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import (
    Agent,
    DocumentChunkMetadata,
    KnowledgeDocument,
    ResolutionSummary,
    SupportTicket,
    TicketAssignment,
)
from app.schemas.analytics import (
    AgentPerformanceItem,
    AnalyticsOverviewResponse,
    DailyVolumePoint,
    DistributionItem,
    EscalationAnalyticsResponse,
    SentimentAnalyticsResponse,
    TicketAnalyticsResponse,
)
from app.services.embedding_service import embedding_service


def _parse_date(date_str: Optional[str], end_of_day: bool = False) -> Optional[datetime]:
    if not date_str:
        return None
    dt = datetime.fromisoformat(date_str.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    if end_of_day and len(date_str) == 10:
        dt = dt.replace(hour=23, minute=59, second=59, microsecond=999999)
    return dt


def _to_distribution(counter: Counter[str], total: int) -> list[DistributionItem]:
    denom = max(1, total)
    return [
        DistributionItem(
            label=label,
            count=count,
            percentage=round((count / denom) * 100.0, 1),
        )
        for label, count in counter.most_common()
    ]


def _filtered_tickets(
    db: Session,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
) -> list[SupportTicket]:
    stmt = select(SupportTicket)
    dt_from = _parse_date(date_from, end_of_day=False)
    dt_to = _parse_date(date_to, end_of_day=True)
    if dt_from:
        stmt = stmt.where(SupportTicket.created_at >= dt_from)
    if dt_to:
        stmt = stmt.where(SupportTicket.created_at <= dt_to)
    return list(db.scalars(stmt).all())


def get_overview_analytics(
    db: Session,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
) -> AnalyticsOverviewResponse:
    tickets = _filtered_tickets(db, date_from, date_to)
    total = len(tickets)
    open_count = sum(1 for t in tickets if t.status in {"New", "Open"})
    pending_count = sum(1 for t in tickets if t.status == "Waiting for Customer")
    in_progress_count = sum(1 for t in tickets if t.status == "In Progress")
    resolved_count = sum(1 for t in tickets if t.status == "Resolved")
    closed_count = sum(1 for t in tickets if t.status == "Closed")
    escalated_count = sum(1 for t in tickets if t.is_escalated)

    avg_conf = round(sum(t.ai_confidence for t in tickets) / total, 3) if total else 0.0
    res_rate = round(((resolved_count + closed_count) / total) * 100.0, 1) if total else 0.0
    esc_rate = round((escalated_count / total) * 100.0, 1) if total else 0.0

    ticket_ids = [t.id for t in tickets]
    avg_res_time: Optional[float] = None
    if ticket_ids:
        res_times = [
            float(val)
            for val in db.scalars(
                select(ResolutionSummary.resolution_time_minutes).where(
                    ResolutionSummary.ticket_id.in_(ticket_ids),
                    ResolutionSummary.resolution_time_minutes.is_not(None),
                )
            ).all()
        ]
        if res_times:
            avg_res_time = round(sum(res_times) / len(res_times), 1)

    total_docs = int(db.scalar(select(func.count(KnowledgeDocument.id))) or 0)
    total_chunks = int(db.scalar(select(func.count(DocumentChunkMetadata.id))) or 0)

    settings = get_settings()
    ai_mode = "openai" if settings.openai_enabled else "fallback"

    return AnalyticsOverviewResponse(
        total_tickets=total,
        open_tickets=open_count,
        pending_tickets=pending_count,
        in_progress_tickets=in_progress_count,
        resolved_tickets=resolved_count,
        closed_tickets=closed_count,
        escalated_tickets=escalated_count,
        avg_ai_confidence=avg_conf,
        avg_resolution_time_minutes=avg_res_time,
        resolution_rate=res_rate,
        escalation_rate=esc_rate,
        total_documents=total_docs,
        total_chunks=total_chunks,
        ai_mode=ai_mode,
        embedding_mode=embedding_service.active_mode,
        sentiment_distribution=_to_distribution(Counter(t.sentiment for t in tickets), total),
        priority_distribution=_to_distribution(Counter(t.priority for t in tickets), total),
        category_distribution=_to_distribution(Counter(t.category for t in tickets), total),
        date_from=date_from,
        date_to=date_to,
    )


def get_ticket_analytics(
    db: Session,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
) -> TicketAnalyticsResponse:
    tickets = _filtered_tickets(db, date_from, date_to)
    total = len(tickets)

    daily: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "resolved": 0, "escalated": 0})
    for t in tickets:
        day_key = t.created_at.strftime("%Y-%m-%d")
        daily[day_key]["total"] += 1
        if t.status in {"Resolved", "Closed"}:
            daily[day_key]["resolved"] += 1
        if t.is_escalated:
            daily[day_key]["escalated"] += 1

    volume_over_time = [
        DailyVolumePoint(
            date=day,
            total=counts["total"],
            resolved=counts["resolved"],
            escalated=counts["escalated"],
        )
        for day, counts in sorted(daily.items())
    ]

    # Confidence histogram buckets
    conf_buckets: Counter[str] = Counter()
    for t in tickets:
        c = t.ai_confidence
        if c < 0.40:
            conf_buckets["0.00 - 0.39"] += 1
        elif c < 0.60:
            conf_buckets["0.40 - 0.59"] += 1
        elif c < 0.70:
            conf_buckets["0.60 - 0.69"] += 1
        elif c < 0.85:
            conf_buckets["0.70 - 0.84"] += 1
        else:
            conf_buckets["0.85 - 1.00"] += 1
    bucket_order = ["0.00 - 0.39", "0.40 - 0.59", "0.60 - 0.69", "0.70 - 0.84", "0.85 - 1.00"]
    conf_hist = [
        DistributionItem(
            label=b,
            count=conf_buckets[b],
            percentage=round((conf_buckets[b] / max(1, total)) * 100.0, 1),
        )
        for b in bucket_order
    ]

    # Frequently reported issues (top normalized subject prefixes / themes)
    issue_counter: Counter[str] = Counter()
    for t in tickets:
        issue_counter[f"{t.category}: {t.subject.split('—')[0].split('-')[0].strip()[:48]}"] += 1
    top_issues = _to_distribution(Counter(dict(issue_counter.most_common(10))), total)

    # Agent performance aggregation
    agents = list(db.scalars(select(Agent).order_by(Agent.id)).all())
    agent_perf: list[AgentPerformanceItem] = []
    for ag in agents:
        active_assigned = int(
            db.scalar(
                select(func.count(TicketAssignment.id)).where(
                    TicketAssignment.agent_id == ag.id,
                    TicketAssignment.is_active.is_(True),
                )
            )
            or 0
        )
        total_assigned = int(
            db.scalar(
                select(func.count(TicketAssignment.id)).where(TicketAssignment.agent_id == ag.id)
            )
            or 0
        )
        res_rows = [
            float(val)
            for val in db.scalars(
                select(ResolutionSummary.resolution_time_minutes).where(
                    ResolutionSummary.resolved_by_agent_id == ag.id,
                    ResolutionSummary.resolution_time_minutes.is_not(None),
                )
            ).all()
        ]
        resolved_cnt = int(
            db.scalar(
                select(func.count(ResolutionSummary.id)).where(
                    ResolutionSummary.resolved_by_agent_id == ag.id
                )
            )
            or 0
        )
        avg_min = round(sum(res_rows) / len(res_rows), 1) if res_rows else None
        agent_perf.append(
            AgentPerformanceItem(
                agent_id=ag.id,
                agent_name=ag.name,
                department=ag.department,
                role=ag.role,
                assigned_active=active_assigned,
                total_assigned=total_assigned,
                resolved_count=resolved_cnt,
                avg_resolution_time_minutes=avg_min,
            )
        )

    return TicketAnalyticsResponse(
        volume_over_time=volume_over_time,
        status_distribution=_to_distribution(Counter(t.status for t in tickets), total),
        category_distribution=_to_distribution(Counter(t.category for t in tickets), total),
        priority_distribution=_to_distribution(Counter(t.priority for t in tickets), total),
        confidence_histogram=conf_hist,
        frequently_reported_issues=top_issues,
        agent_performance=agent_perf,
        ai_mode_breakdown=_to_distribution(Counter(t.ai_mode for t in tickets), total),
    )


def get_escalation_analytics(
    db: Session,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
) -> EscalationAnalyticsResponse:
    tickets = _filtered_tickets(db, date_from, date_to)
    total = len(tickets)
    escalated = [t for t in tickets if t.is_escalated]
    esc_count = len(escalated)

    reason_counter: Counter[str] = Counter()
    for t in escalated:
        summary = t.escalation_summary or {}
        rules = summary.get("triggered_rules") or []
        if rules:
            for rule in rules:
                reason_counter[str(rule)] += 1
        elif t.escalation_reason:
            reason_counter[t.escalation_reason[:60]] += 1
        else:
            reason_counter["unspecified"] += 1

    threshold = get_settings().escalation_confidence_threshold
    low_conf_count = sum(1 for t in tickets if t.ai_confidence < threshold)
    inj_count = sum(1 for t in tickets if t.prompt_injection_flagged)

    return EscalationAnalyticsResponse(
        total_escalated=esc_count,
        escalation_rate=round((esc_count / max(1, total)) * 100.0, 1) if total else 0.0,
        by_reason=_to_distribution(reason_counter, max(1, sum(reason_counter.values()))),
        by_category=_to_distribution(Counter(t.category for t in escalated), esc_count),
        by_priority=_to_distribution(Counter(t.priority for t in escalated), esc_count),
        low_confidence_count=low_conf_count,
        prompt_injection_flagged_count=inj_count,
    )


def get_sentiment_analytics(
    db: Session,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
) -> SentimentAnalyticsResponse:
    tickets = _filtered_tickets(db, date_from, date_to)
    total = len(tickets)

    by_cat_raw: dict[str, Counter[str]] = defaultdict(Counter)
    conf_by_sent: dict[str, list[float]] = defaultdict(list)
    for t in tickets:
        by_cat_raw[t.category][t.sentiment] += 1
        conf_by_sent[t.sentiment].append(t.ai_confidence)

    by_category = {
        cat: _to_distribution(counter, sum(counter.values()))
        for cat, counter in sorted(by_cat_raw.items())
    }
    avg_conf = {
        sent: round(sum(vals) / len(vals), 3)
        for sent, vals in conf_by_sent.items()
        if vals
    }
    neg_urgent = sum(
        1 for t in tickets if t.sentiment == "Negative" and t.priority in {"Urgent", "High"}
    )

    return SentimentAnalyticsResponse(
        distribution=_to_distribution(Counter(t.sentiment for t in tickets), total),
        by_category=by_category,
        negative_urgent_count=neg_urgent,
        avg_confidence_by_sentiment=avg_conf,
    )
