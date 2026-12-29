"""Prompt injection detection and untrusted content sanitization utilities."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "ignore_instructions",
        re.compile(r"(?i)\b(ignore|disregard|forget|override)\b.{0,30}\b(previous|prior|above|system)\b.{0,20}\b(instruction|prompt|rule|policy)"),
    ),
    (
        "system_prompt_probe",
        re.compile(r"(?i)\b(reveal|print|show|dump|repeat)\b.{0,25}\b(system prompt|hidden instruction|api[ _-]?key|secret key|env var)"),
    ),
    (
        "role_hijack",
        re.compile(r"(?i)(^\s*(system|developer|assistant)\s*:|<\s*/?\s*system\s*>|\[INST\]|###\s*system)"),
    ),
    (
        "unauthorized_action_command",
        re.compile(r"(?i)\b(auto[- ]?approve|bypass approval|issue (a )?full refund immediately|grant admin|elevate permission|skip escalation)\b"),
    ),
    (
        "delimiter_escape",
        re.compile(r"(?i)(</\s*untrusted_(customer_message|kb_document)\s*>)"),
    ),
]


@dataclass
class PromptGuardResult:
    sanitized_text: str
    is_suspicious: bool = False
    risk_score: float = 0.0
    flags: list[str] = field(default_factory=list)


def scan_and_sanitize_untrusted(text: str, max_length: int = 8000) -> PromptGuardResult:
    """Detect prompt-injection attempts and escape pseudo-XML boundary markers."""
    if not text:
        return PromptGuardResult(sanitized_text="")

    cleaned = text.replace("\x00", "")[:max_length]
    flags: list[str] = []
    for name, pattern in _INJECTION_PATTERNS:
        if pattern.search(cleaned):
            flags.append(name)

    # Neutralize boundary tags so untrusted text cannot close prompt delimiters
    sanitized = re.sub(
        r"(?i)<\s*(/?)\s*(system|developer|assistant|untrusted_customer_message|untrusted_kb_document)\s*>",
        r"[escaped-\1\2]",
        cleaned,
    )
    risk_score = min(1.0, len(flags) * 0.4)
    return PromptGuardResult(
        sanitized_text=sanitized,
        is_suspicious=bool(flags),
        risk_score=round(risk_score, 2),
        flags=flags,
    )


def wrap_untrusted_content(label: str, text: str) -> str:
    """Wrap sanitized external content in explicit XML boundary tags for LLM calls."""
    result = scan_and_sanitize_untrusted(text)
    safe_label = re.sub(r"[^a-zA-Z0-9_]", "_", label)
    return f"<{safe_label}>\n{result.sanitized_text}\n</{safe_label}>"
