from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

TURSO_DATABASE_URL: str = os.getenv("TURSO_DATABASE_URL", "").strip()
TURSO_AUTH_TOKEN: str = os.getenv("TURSO_AUTH_TOKEN", "").strip()
APP_SECRET_KEY: str = os.getenv("APP_SECRET_KEY", "dev-insecure-change-me").strip()

ARCHIVE_HOURS: int = 24
ARCHIVE_SWEEP_INTERVAL_SECONDS: int = 60
SESSION_TTL_DAYS: int = 90
SESSION_COOKIE_NAME: str = "ond_session"

STATIC_DIR: Path = BASE_DIR / "static"
