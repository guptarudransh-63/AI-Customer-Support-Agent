"""Multi-factor evidence-based confidence calibration service.

Never blindly trusts an LLM's self-reported confidence score.
"""

from __future__ import annotations

from typing import Optional

from app.core.config import get_settings
from app.schemas.ai import ConfidenceBreakdown, SourceCitation
from app.utils.text_utils import tokenize_keywords

_STOP_FILLER = {
    "hello", "hi", "dear", "thank", "thanks", "sorry", "understand", "please",
    "let", "know", "team", "agent", "representative", "assist", "assistance",
    "help", "reach", "out", "moment", "review", "currently", "message",
    "documentation", "information", "additional", "details", "contact",
}


def compute_grounding_score(response_text: str, citations: list[SourceCitation]) -> tuple[float, str]:
    """Estimate how strongly claims in the draft response are anchored in retrieved KB excerpts."""
    if not citations:
        return 0.12, "No knowledge-base sources retrieved; response cannot be verified against documentation."

    kb_tokens: set[str] = set()
    for c in citations:
        kb_tokens.update(tokenize_keywords(c.excerpt))
        kb_tokens.update(tokenize_keywords(c.document_title))

    resp_tokens = tokenize_keywords(response_text) - _STOP_FILLER
    if not resp_tokens:
        return 0.25, "Draft response contains insufficient substantive content to verify grounding."

    matched = resp_tokens & kb_tokens
    overlap_ratio = len(matched) / max(1, len(resp_tokens))

    # Map empirical overlap to calibrated [0.15, 0.96] grounding score
    score = min(0.96, 0.25 + overlap_ratio * 1.20)
    if len(matched) >= 6:
        score = max(score, 0.78)
    elif len(matched) >= 4:
        score = max(score, 0.68)
    note = f"{len(matched)}/{len(resp_tokens)} substantive response terms grounded in {len(citations)} retrieved excerpt(s)."
    return round(score, 3), note


def evaluate_confidence(
    *,
    response_text: str,
    citations: list[SourceCitation],
    classification_quality: float,
    llm_self_confidence: Optional[float] = None,
    ai_mode: str = "fallback",
    threshold: Optional[float] = None,
) -> ConfidenceBreakdown:
    """Compute an evidence-based confidence score from retrieval, grounding, and classification quality."""
    settings = get_settings()
    conf_threshold = threshold if threshold is not None else settings.escalation_confidence_threshold

    if not citations:
        top_score = 0.0
        retrieval_score = 0.0
    else:
        scores = sorted((c.relevance_score for c in citations), reverse=True)
        top_score = scores[0]
        top3_mean = sum(scores[:3]) / min(3, len(scores))
        retrieval_score = min(1.0, 0.65 * top_score + 0.35 * top3_mean)

    grounding_score, grounding_note = compute_grounding_score(response_text, citations)
    cls_quality = max(0.0, min(1.0, classification_quality))

    # Core weighted evidence score
    evidence_score = (0.45 * retrieval_score) + (0.35 * grounding_score) + (0.20 * cls_quality)

    # Hard caps when supporting evidence is weak or missing
    if not citations:
        evidence_score = min(evidence_score, 0.30)
    elif top_score < settings.escalation_low_knowledge_threshold:
        evidence_score = min(evidence_score, 0.52)

    # If the LLM itself expresses lower confidence than evidence suggests, respect the caution
    # Never allow LLM self-confidence to inflate a weak evidence score
    if llm_self_confidence is not None:
        clamped_llm = max(0.0, min(1.0, llm_self_confidence))
        if clamped_llm < evidence_score:
            evidence_score = 0.70 * evidence_score + 0.30 * clamped_llm

    # Slight transparency discount in offline deterministic fallback mode so marginal tickets route carefully
    if ai_mode == "fallback" and citations and top_score < 0.50:
        evidence_score = max(0.0, evidence_score - 0.05)

    final_score = round(max(0.0, min(1.0, evidence_score)), 3)

    return ConfidenceBreakdown(
        final_confidence=final_score,
        retrieval_score=round(retrieval_score, 3),
        grounding_score=round(grounding_score, 3),
        classification_quality=round(cls_quality, 3),
        llm_self_confidence=round(llm_self_confidence, 3) if llm_self_confidence is not None else None,
        threshold=round(conf_threshold, 3),
        top_chunk_score=round(top_score, 3),
        retrieved_chunk_count=len(citations),
        grounding_notes=grounding_note,
    )
