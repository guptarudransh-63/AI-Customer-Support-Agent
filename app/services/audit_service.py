"""Audit logging service for tracking ticket, approval, KB, and security events."""

from __future__ import annotations

from typing import Any, Optional

from sqlalchemy.orm import Session

from app.models import AuditLog


def record_audit(
    db: Session,
    *,
    entity_type: str,
    entity_id: str | int,
    action: str,
    actor_type: str = "system",
    actor_id: Optional[str | int] = None,
    actor_email: Optional[str] = None,
    details: Optional[dict[str, Any]] = None,
    ip_address: Optional[str] = None,
) -> AuditLog:
    """Append an immutable audit log entry to the current session."""
    entry = AuditLog(
        entity_type=entity_type,
        entity_id=str(entity_id),
        action=action,
        actor_type=actor_type,
        actor_id=str(actor_id) if actor_id is not None else None,
        actor_email=actor_email,
        details=details or {},
        ip_address=ip_address,
    )
    db.add(entry)
    return entry
