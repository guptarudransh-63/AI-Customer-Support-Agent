"""Health and operational status endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.services.embedding_service import embedding_service
from app.services.vector_store import vector_store

router = APIRouter(tags=["Health"])


@router.get("/health")
def health_check(db: Session = Depends(get_db)) -> dict:
    settings = get_settings()
    db_ok = True
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False

    emb_mode = embedding_service.active_mode
    return {
        "status": "healthy" if db_ok else "degraded",
        "app_name": settings.app_name,
        "environment": settings.app_env,
        "database_connected": db_ok,
        "database_dialect": "sqlite" if settings.is_sqlite else "postgresql",
        "openai_enabled": settings.openai_enabled,
        "ai_mode": "openai" if settings.openai_enabled else "fallback",
        "embedding_mode": emb_mode,
        "vector_chunks_indexed": vector_store.collection_count(emb_mode),
        "escalation_confidence_threshold": settings.escalation_confidence_threshold,
    }
