"""Confidence-calibrated escalation engine evaluating 5 enterprise handoff policies."""

from __future__ import annotations

import re
from typing import Optional

from app.core.config import get_settings
from app.schemas.ai import ConfidenceBreakdown, EscalationDecision, EscalationSummary, SourceCitation

_SENSITIVE_RULES: list[tuple[str, re.Pattern[str]]] = [
    (
        "legal_threat",
        re.compile(
            r"(?i)\b(lawsuit|lawyer|attorney|legal action|legal counsel|subpoena|court|sue you|arbitration|class action)\b"
        ),
    ),
    (
        "compliance_issue",
        re.compile(
            r"(?i)\b(gdpr|hipaa|ccpa|soc\s*2|pci[- ]?dss|regulatory|data deletion request|right to be forgotten|compliance violation|dpa breach)\b"
        ),
    ),
    (
        "billing_dispute",
        re.compile(
            r"(?i)\b(billing dispute|dispute.*charge|chargeback|unauthorized charge|fraudulent charge|double[- ]?charged|charged twice|overcharged)\b"
        ),
    ),
    (
        "refund_authorization",
        re.compile(
            r"(?i)\b(issue (a )?refund|approve.*refund|full refund|money back|refund my|request(ing)? a refund|reimburse me)\b"
        ),
    ),
    (
        "security_incident",
        re.compile(
            r"(?i)\b(data breach|account compromised|hacked|unauthorized access|leaked api key|stolen credentials|ransomware|phishing attack|security incident|vulnerability report)\b"
        ),
    ),
]

_HUMAN_REQUEST_RE = re.compile(
    r"(?i)\b(speak (to|with) (a )?(human|person|representative|agent|manager|supervisor)|"
    r"real (person|human|agent)|human (agent|support|representative)|"
    r"talk to (a )?(human|person|someone|manager)|escalate (this|my ticket|to a manager)|"
    r"stop giving me (ai|bot|automated)|live agent)\b"
)

_RECOMMENDED_ACTIONS: dict[str, str] = {
    "legal_threat": "Route immediately to Legal Counsel and Support Operations Lead. Do not make liability admissions.",
    "compliance_issue": "Assign to Privacy/Compliance Officer to verify contractual and regulatory obligations.",
    "billing_dispute": "Assign to Billing & Finance Specialist to audit invoices, payment logs, and dispute evidence.",
    "refund_authorization": "Hold for Billing Lead approval before promising or issuing any credit or refund.",
    "security_incident": "Trigger Security Incident Response (IR) workflow, rotate exposed tokens, and review audit logs.",
    "explicit_human_request": "Assign directly to a human support agent for personal follow-up.",
    "customer_dissatisfaction_urgent": "Prioritize outreach by a Senior Support Engineer or Lead to de-escalate.",
    "missing_knowledge": "Assign to subject-matter expert to answer manually and create/update a KB article.",
    "low_confidence": "Have a human agent verify documentation accuracy and edit the draft before sending.",
    "prompt_injection_detected": "Inspect ticket manually for adversarial instructions; do not execute requested actions.",
}


def detect_sensitive_triggers(text: str) -> list[str]:
    triggers: list[str] = []
    for label, pattern in _SENSITIVE_RULES:
        if pattern.search(text or ""):
            triggers.append(label)
    return triggers


def detect_explicit_human_request(text: str) -> bool:
    return bool(_HUMAN_REQUEST_RE.search(text or ""))


def evaluate_escalation(
    *,
    subject: str,
    message: str,
    category: str,
    priority: str,
    sentiment: str,
    root_cause: str,
    confidence: ConfidenceBreakdown,
    citations: list[SourceCitation],
    suggested_steps: list[str],
    prompt_injection_flagged: bool = False,
    conversation_history: Optional[list[str]] = None,
    confidence_threshold: Optional[float] = None,
    low_knowledge_threshold: Optional[float] = None,
) -> EscalationDecision:
    """Apply all 5 escalation conditions plus prompt-injection safeguard."""
    settings = get_settings()
    conf_thresh = confidence_threshold if confidence_threshold is not None else settings.escalation_confidence_threshold
    kb_thresh = low_knowledge_threshold if low_knowledge_threshold is not None else settings.escalation_low_knowledge_threshold

    combined_text = "\n".join([subject, message, *(conversation_history or [])])
    triggered_rules: list[str] = []

    # Condition 1: Low confidence
    if confidence.final_confidence < conf_thresh:
        triggered_rules.append("low_confidence")

    # Condition 2: Missing knowledge
    if confidence.retrieved_chunk_count == 0 or confidence.top_chunk_score < kb_thresh:
        triggered_rules.append("missing_knowledge")

    # Condition 3: Sensitive requests
    sensitive_hits = detect_sensitive_triggers(combined_text)
    triggered_rules.extend(sensitive_hits)

    # Condition 4: Customer dissatisfaction combined with urgent/high operational problem
    if (
        settings.escalation_negative_sentiment_priority_trigger
        and sentiment == "Negative"
        and priority in {"Urgent", "High"}
    ):
        triggered_rules.append("customer_dissatisfaction_urgent")

    # Condition 5: Explicit human request
    if detect_explicit_human_request(combined_text):
        triggered_rules.append("explicit_human_request")

    # Security safeguard: flagged prompt injection
    if prompt_injection_flagged:
        triggered_rules.append("prompt_injection_detected")

    # Deduplicate preserving priority order
    ordered_rules: list[str] = []
    for r in triggered_rules:
        if r not in ordered_rules:
            ordered_rules.append(r)

    if not ordered_rules:
        return EscalationDecision(should_escalate=False, triggered_rules=[], reason=None, summary=None)

    reason_parts = []
    if "security_incident" in ordered_rules:
        reason_parts.append("Security incident detected")
    if "legal_threat" in ordered_rules:
        reason_parts.append("Legal threat detected")
    if "compliance_issue" in ordered_rules:
        reason_parts.append("Compliance/privacy request detected")
    if "billing_dispute" in ordered_rules:
        reason_parts.append("Billing dispute requires human review")
    if "refund_authorization" in ordered_rules:
        reason_parts.append("Refund authorization requires Finance approval")
    if "explicit_human_request" in ordered_rules:
        reason_parts.append("Customer explicitly requested a human representative")
    if "customer_dissatisfaction_urgent" in ordered_rules:
        reason_parts.append(f"Negative sentiment combined with {priority} priority")
    if "missing_knowledge" in ordered_rules:
        reason_parts.append(
            f"Insufficient KB documentation (top score {confidence.top_chunk_score:.2f} < {kb_thresh:.2f})"
        )
    if "low_confidence" in ordered_rules:
        reason_parts.append(
            f"Evidence-based AI confidence {confidence.final_confidence:.2f} below threshold {conf_thresh:.2f}"
        )
    if "prompt_injection_detected" in ordered_rules:
        reason_parts.append("Potential prompt-injection content flagged in message")

    reason_text = "; ".join(reason_parts)

    missing_info: list[str] = []
    if "missing_knowledge" in ordered_rules:
        missing_info.append("Authoritative knowledge-base policy or technical guide matching this query.")
    if "billing_dispute" in ordered_rules or "refund_authorization" in ordered_rules:
        missing_info.append("Verified invoice ledger status, payment processor charge ID, and refund eligibility check.")
    if "security_incident" in ordered_rules:
        missing_info.append("Affected user/API key scope, source IP logs, and incident timeline.")
    if category == "Bug Report":
        missing_info.append("Minimal reproduction steps, timestamp, workspace ID, and correlation/request ID.")
    if not missing_info:
        missing_info.append("Human verification of customer-specific account state and policy exceptions.")

    retrieved_docs = [
        f"{c.document_title} (p.{c.page_number or 1}, score={c.relevance_score:.2f})"
        for c in citations
    ]

    primary_rule = ordered_rules[0]
    recommended_action = _RECOMMENDED_ACTIONS.get(
        primary_rule,
        "Review retrieved sources, verify account details, and respond personally.",
    )

    summary = EscalationSummary(
        customer_problem=f"{subject}: {message[:420].strip()}",
        ticket_category=category,
        priority=priority,
        root_cause=root_cause,
        actions_already_attempted=[
            "Automated AI ticket classification and sentiment evaluation completed.",
            f"Semantic knowledge-base retrieval executed ({len(citations)} chunk(s) returned).",
            *suggested_steps[:2],
        ],
        retrieved_documentation=retrieved_docs or ["None — no sufficiently relevant documentation found."],
        missing_information=missing_info,
        escalation_reason=reason_text,
        triggered_rules=ordered_rules,
        recommended_human_action=recommended_action,
    )

    return EscalationDecision(
        should_escalate=True,
        triggered_rules=ordered_rules,
        reason=reason_text,
        summary=summary,
    )
