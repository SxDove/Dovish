"""Central runtime configuration for the Dovish backend.

Secrets are only read from environment variables or backend/.env. Never log or
return the values of tokens, cookies, or API keys.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    app_env: str
    database_url: str
    cors_origins: tuple[str, ...]
    tushare_token: str
    tushare_rate_limit_per_minute: int
    raw_data_dir: Path
    ths_cookie: str
    em_api_key: str

    @property
    def is_development(self) -> bool:
        return self.app_env.lower() in {"dev", "development", "local"}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    load_dotenv(BACKEND_ROOT / ".env", override=False)
    raw_origins = os.getenv("CORS_ORIGINS", "http://localhost:3000")
    origins = tuple(item.strip() for item in raw_origins.split(",") if item.strip())
    try:
        rate_limit = int(os.getenv("TUSHARE_RATE_LIMIT_PER_MINUTE", "480"))
    except ValueError:
        rate_limit = 480
    raw_dir = Path(os.getenv("DOVISH_RAW_DATA_DIR", str(BACKEND_ROOT / "data" / "raw"))).expanduser()
    return Settings(
        app_env=os.getenv("APP_ENV", "development").strip().lower(),
        database_url=os.getenv(
            "DATABASE_URL",
            "postgresql+psycopg2://dovish:dovish_dev_password@127.0.0.1:5432/dovish",
        ).strip(),
        cors_origins=origins or ("http://localhost:3000",),
        tushare_token=os.getenv("TUSHARE_TOKEN", "").strip(),
        tushare_rate_limit_per_minute=max(1, rate_limit),
        raw_data_dir=raw_dir.resolve(),
        ths_cookie=os.getenv("THS_COOKIE", "").strip(),
        em_api_key=os.getenv("EM_API_KEY", "").strip(),
    )
