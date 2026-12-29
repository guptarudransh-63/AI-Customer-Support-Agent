"""Tests for classification, evidence-based confidence calibration, escalation rules, and RAG mocking."""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

from app.schemas.ai import SourceCitation
from app.services import classification_service, document_service, rag_service
from app.services.confidence_service import evaluate_confidence
from app.services.escalation_service import evaluate_escalation


def test_deterministic_classification_categories():
    c_bill = classification_service.deterministic_classify(
        "Double charged invoice", "Please check my billing charge and refund."
    )
    assert c_bill.category.value == "Billing"
    assert c_bill.priority.value == "High"
    assert c_bill.sentiment.value == "Negative"
    assert c_bill.ai_mode == "fallback"

    c_sso = classification_service.deterministic_classify(
        "SAML SSO login broken", "Users cannot sign in with Okta MFA."
    )
    assert c_sso.category.value == "Account Access"

    c_pos = classification_service.deterministic_classify(
        "Awesome onboarding", "Thank you for the great support!"
    )
    assert c_pos.sentiment.value == "Positive"


def test_confidence_never_blindly_trusts_llm_self_report():
    # Zero citations + LLM claiming 0.99 confidence -> MUST stay capped low!
    conf = evaluate_confidence(
        response_text="Sure, your refund is approved for 30 days.",
        citations=[],
        classification_quality=0.90,
        llm_self_confidence=0.99,
        ai_mode="openai",
    )
    assert conf.final_confidence <= 0.30
    assert conf.retrieval_score == 0.0

    # Strong citations -> calibrated higher
    citations = [
        SourceCitation(
            document_id=1,
            doc_uid="doc_1",
            document_title="API Rate Limits",
            filename="api.txt",
            chunk_id="c1",
            page_number=1,
            relevance_score=0.88,
            excerpt="Growth plan API rate limit is 300 requests per minute with Retry-After header on HTTP 429.",
        )
    ]
    conf_strong = evaluate_confidence(
        response_text="Growth plan API rate limit is 300 requests per minute and HTTP 429 includes the Retry-After header.",
        citations=citations,
        classification_quality=0.85,
        llm_self_confidence=0.90,
        ai_mode="openai",
    )
    assert conf_strong.final_confidence >= 0.72


def test_all_five_escalation_conditions():
    low_conf = evaluate_confidence(
        response_text="Uncertain draft",
        citations=[],
        classification_quality=0.5,
    )
    # 1. Low confidence + 2. Missing knowledge
    dec_low = evaluate_escalation(
        subject="Custom SAP integration",
        message="Do you support ABAP RFC?",
        category="Technical Support",
        priority="Medium",
        sentiment="Neutral",
        root_cause="Unknown",
        confidence=low_conf,
        citations=[],
        suggested_steps=[],
    )
    assert dec_low.should_escalate is True
    assert "low_confidence" in dec_low.triggered_rules
    assert "missing_knowledge" in dec_low.triggered_rules
    assert dec_low.summary is not None

    strong_cit = [
        SourceCitation(
            document_id=1,
            doc_uid="doc_1",
            document_title="Policy",
            filename="policy.md",
            chunk_id="c1",
            page_number=1,
            relevance_score=0.90,
            excerpt="Billing policy details refund authorization invoice.",
        )
    ]
    high_conf = evaluate_confidence(
        response_text="Billing policy details refund authorization invoice.",
        citations=strong_cit,
        classification_quality=0.90,
    )

    # 3. Sensitive requests (legal / billing dispute / refund / security)
    dec_sens = evaluate_escalation(
        subject="Billing dispute",
        message="I was double charged and my attorney will file a lawsuit unless you issue a refund.",
        category="Billing",
        priority="Urgent",
        sentiment="Negative",
        root_cause="Duplicate charge",
        confidence=high_conf,
        citations=strong_cit,
        suggested_steps=[],
    )
    assert "billing_dispute" in dec_sens.triggered_rules
    assert "legal_threat" in dec_sens.triggered_rules
    assert "refund_authorization" in dec_sens.triggered_rules
    # 4. Customer dissatisfaction + urgent
    assert "customer_dissatisfaction_urgent" in dec_sens.triggered_rules

    # 5. Explicit human request
    dec_human = evaluate_escalation(
        subject="Setup question",
        message="Please let me speak to a human representative.",
        category="General",
        priority="Low",
        sentiment="Neutral",
        root_cause="Needs human",
        confidence=high_conf,
        citations=strong_cit,
        suggested_steps=[],
    )
    assert "explicit_human_request" in dec_human.triggered_rules


def test_rag_service_with_mocked_openai_chat(db_session, monkeypatch):
    document_service.ingest_document(
        db_session,
        filename="rate_limits.txt",
        content=b"Growth plan allows 300 requests per minute. On HTTP 429 obey the Retry-After header.",
        title="API Rate Limits",
        category="Technical Support",
    )
    monkeypatch.setenv("OPENAI_API_KEY", "sk-mock-valid-key-1234567890")
    from app.core.config import get_settings

    get_settings.cache_clear()

    fake_completion = MagicMock()
    fake_completion.choices = [
        MagicMock(
            message=MagicMock(
                content=json.dumps(
                    {
                        "suggested_response": "According to [API Rate Limits, p.1], the Growth plan allows 300 requests per minute. On HTTP 429, honor the Retry-After header.",
                        "root_cause": "Rate limit exceeded on Growth plan.",
                        "troubleshooting_steps": ["Honor Retry-After header", "Add exponential backoff"],
                        "llm_self_confidence": 0.88,
                    }
                )
            )
        )
    ]

    with patch("openai.OpenAI") as mock_openai_cls:
        mock_instance = mock_openai_cls.return_value
        mock_instance.chat.completions.create.return_value = fake_completion
        # Let embeddings fall back locally cleanly in test
        mock_instance.embeddings.create.side_effect = RuntimeError("offline")

        draft = rag_service.generate_grounded_draft(
            db_session,
            customer_name="Jane Doe",
            subject="HTTP 429 rate limit",
            message="What is the Growth plan rate limit and Retry-After behavior?",
            category="Technical Support",
            priority="Medium",
            sentiment="Neutral",
            probable_root_cause="Quota hit",
            suggested_steps=["Check headers"],
            classification_quality=0.85,
        )

    assert draft.ai_mode == "openai"
    assert "300 requests per minute" in draft.suggested_response
    assert len(draft.source_references) >= 1
    get_settings.cache_clear()
