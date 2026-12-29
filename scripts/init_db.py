"""Initialize database schema and default staff accounts."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.config import get_settings
from app.db.migrations import init_db
from app.db.session import get_session_factory
from app.services.auth_service import ensure_default_agents


def main() -> None:
    settings = get_settings()
    settings.ensure_directories()
    init_db()
    with get_session_factory()() as db:
        agents = ensure_default_agents(db)
    print(f"Database initialized ({'sqlite' if settings.is_sqlite else 'postgresql'}).")
    print(f"Ensured {len(agents)} default staff accounts.")


if __name__ == "__main__":
    main()
