"""Shared pytest fixtures providing isolated SQLite DB and ChromaDB directory per test run."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.config import get_settings
from app.core.rate_limit import rate_limiter
from app.db.migrations import init_db
from app.db.session import configure_database, get_session_factory
from app.main import create_app
from app.services.auth_service import ensure_default_agents
from app.services.vector_store import vector_store


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolate database, ChromaDB, uploads, and force deterministic offline mode."""
    db_file = tmp_path / "test_support.db"
    chroma_dir = tmp_path / "chroma_test"
    uploads_dir = tmp_path / "uploads_test"

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    monkeypatch.setenv("CHROMA_PERSIST_DIRECTORY", str(chroma_dir))
    monkeypatch.setenv("UPLOADS_DIR", str(uploads_dir))
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
    monkeypatch.setenv("SECRET_KEY", "test-secret-key-at-least-32-chars-long")
    monkeypatch.setenv("SEED_DEFAULT_ADMIN_EMAIL", "admin@supportai.example")
    monkeypatch.setenv("SEED_DEFAULT_ADMIN_PASSWORD", "AdminTestPass!2026")
    monkeypatch.setenv("SEED_DEFAULT_AGENT_EMAIL", "agent@supportai.example")
    monkeypatch.setenv("SEED_DEFAULT_AGENT_PASSWORD", "AgentTestPass!2026")

    get_settings.cache_clear()
    settings = get_settings()
    settings.ensure_directories()

    vector_store.reset_client()
    rate_limiter.reset()

    engine = configure_database(settings.database_url)
    init_db(engine)

    yield {
        "settings": settings,
        "db_factory": get_session_factory(),
        "tmp_path": tmp_path,
    }

    engine.dispose()
    vector_store.reset_client()
    get_settings.cache_clear()


@pytest.fixture()
def db_session(isolated_env):
    session = isolated_env["db_factory"]()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(isolated_env):
    app = create_app()
    with TestClient(app) as tc:
        yield tc


@pytest.fixture()
def admin_headers(client: TestClient) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@supportai.example", "password": "AdminTestPass!2026"},
    )
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def agent_headers(client: TestClient) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "agent@supportai.example", "password": "AgentTestPass!2026"},
    )
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
