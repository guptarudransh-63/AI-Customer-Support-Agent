"""Aggregated API v1 router."""

from __future__ import annotations

from fastapi import APIRouter

from app.api import analytics, auth, health, knowledge, tickets

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(tickets.router)
api_router.include_router(knowledge.router)
api_router.include_router(analytics.router)
