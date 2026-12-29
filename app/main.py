"""FastAPI application entry point for AI Customer Support Agent."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as root_health_router
from app.api.router import api_router
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging, get_logger
from app.core.rate_limit import RateLimitMiddleware
from app.db.migrations import init_db
from app.db.session import get_session_factory
from app.services.auth_service import ensure_default_agents

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    configure_logging(debug=settings.debug)
    settings.ensure_directories()
    init_db()
    # Ensure default staff accounts exist on fresh boot so API/UI are immediately usable
    with get_session_factory()() as db:
        ensure_default_agents(db)
    logger.info(
        "Application started",
        extra={
            "structured": {
                "env": settings.app_env,
                "ai_mode": "openai" if settings.openai_enabled else "fallback",
                "database": "sqlite" if settings.is_sqlite else "postgresql",
            }
        },
    )
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=f"{settings.app_name} API",
        description=(
            "Enterprise Intelligent Support Automation Platform providing AI-powered ticket "
            "classification, semantic RAG retrieval over ChromaDB, multi-factor confidence "
            "evaluation, automated escalation, and human-in-the-loop response approval."
        ),
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(RateLimitMiddleware)

    register_exception_handlers(app)

    @app.get("/", tags=["Root"])
    def root() -> dict:
        return {
            "service": settings.app_name,
            "version": "1.0.0",
            "docs": "/docs",
            "health": "/health",
            "api_prefix": settings.api_v1_prefix,
        }

    app.include_router(root_health_router)
    app.include_router(api_router, prefix=settings.api_v1_prefix)
    return app


app = create_app()
