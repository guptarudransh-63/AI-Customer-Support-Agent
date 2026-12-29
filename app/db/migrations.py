"""Lightweight idempotent schema migration runner compatible with SQLite and PostgreSQL."""

from __future__ import annotations

from sqlalchemy import Engine, text

from app.core.logging import get_logger
from app.db.base import Base
from app.db.session import get_engine

logger = get_logger(__name__)

CURRENT_SCHEMA_VERSION = "0001_initial_enterprise_schema"


def _ensure_migrations_table(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version VARCHAR(128) PRIMARY KEY,
                    applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP NOT NULL
                )
                """
            )
        )


def _applied_versions(engine: Engine) -> set[str]:
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT version FROM schema_migrations")).fetchall()
        return {row[0] for row in rows}


def init_db(engine: Engine | None = None) -> None:
    """Create all ORM tables/indexes and record migration version idempotently."""
    # Import models so metadata is fully populated before create_all
    import app.models  # noqa: F401

    target_engine = engine or get_engine()
    _ensure_migrations_table(target_engine)
    Base.metadata.create_all(bind=target_engine)

    applied = _applied_versions(target_engine)
    if CURRENT_SCHEMA_VERSION not in applied:
        with target_engine.begin() as conn:
            conn.execute(
                text("INSERT INTO schema_migrations (version) VALUES (:version)"),
                {"version": CURRENT_SCHEMA_VERSION},
            )
        logger.info("Applied schema migration", extra={"structured": {"version": CURRENT_SCHEMA_VERSION}})
