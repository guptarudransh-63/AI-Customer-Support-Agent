"""Structured logging configuration with PII and secret redaction."""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import datetime, timezone
from typing import Any

_EMAIL_RE = re.compile(r"([a-zA-Z0-9._%+-])[a-zA-Z0-9._%+-]*(@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,})")
_SECRET_RE = re.compile(
    r"(?i)(api[_-]?key|authorization|bearer|password|secret|token)\s*([:=])\s*['\"]?([^\s,'\"\}]+)"
)
_OPENAI_KEY_RE = re.compile(r"\bsk-[a-zA-Z0-9_-]{16,}\b")


def redact_sensitive_text(text: str) -> str:
    """Mask emails, bearer tokens, API keys, and passwords before writing logs."""
    if not text:
        return text
    redacted = _OPENAI_KEY_RE.sub("sk-***REDACTED***", text)
    redacted = _SECRET_RE.sub(r"\1\2***REDACTED***", redacted)
    redacted = _EMAIL_RE.sub(r"\1***\2", redacted)
    return redacted


class RedactingJsonFormatter(logging.Formatter):
    """Formats log records as single-line JSON with sensitive data masked."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_sensitive_text(record.getMessage()),
        }
        extra_fields = getattr(record, "structured", None)
        if isinstance(extra_fields, dict):
            safe_extra: dict[str, Any] = {}
            for key, value in extra_fields.items():
                lower_key = key.lower()
                if any(s in lower_key for s in ("password", "secret", "token", "api_key")):
                    safe_extra[key] = "***REDACTED***"
                elif isinstance(value, str):
                    safe_extra[key] = redact_sensitive_text(value)
                else:
                    safe_extra[key] = value
            payload.update(safe_extra)
        if record.exc_info:
            payload["exception"] = redact_sensitive_text(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


def configure_logging(debug: bool = False) -> None:
    """Configure root logger for structured JSON output."""
    root = logging.getLogger()
    level = logging.DEBUG if debug else logging.INFO
    root.setLevel(level)

    if any(isinstance(h.formatter, RedactingJsonFormatter) for h in root.handlers):
        return

    handler = logging.StreamHandler(sys.stdout)
    handler.setLevel(level)
    handler.setFormatter(RedactingJsonFormatter())
    root.handlers = [handler]

    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("chromadb").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
