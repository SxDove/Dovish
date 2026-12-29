"""Verify the configured PostgreSQL connection without printing credentials."""
from __future__ import annotations

import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_ROOT))

from sqlalchemy import text  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.db.session import engine  # noqa: E402


def main() -> int:
    settings = get_settings()
    print("database_host:", engine.url.host)
    print("database_name:", engine.url.database)
    print("app_env:", settings.app_env)
    try:
        with engine.connect() as connection:
            version = connection.execute(text("SELECT version()")).scalar_one()
        print("postgres: OK")
        print(str(version).split(" on ")[0])
        return 0
    except Exception as exc:
        print("postgres: UNAVAILABLE")
        print(type(exc).__name__ + ":", str(exc).splitlines()[0])
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
