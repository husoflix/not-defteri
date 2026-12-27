from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

TURSO_DATABASE_URL: str = os.getenv("TURSO_DATABASE_URL", "").strip()
TURSO_AUTH_TOKEN: str = os.getenv("TURSO_AUTH_TOKEN", "").strip()
APP_SECRET_KEY: str = os.getenv("APP_SECRET_KEY", "dev-insecure-change-me").strip()

IS_VERCEL: bool = os.getenv("VERCEL", "").strip().lower() in {"1", "true"}
IS_RENDER: bool = os.getenv("RENDER", "").strip().lower() in {"1", "true"}
IS_SERVERLESS: bool = IS_VERCEL or bool(os.getenv("AWS_LAMBDA_FUNCTION_NAME"))
IS_PRODUCTION: bool = IS_SERVERLESS or IS_RENDER
ALLOW_EPHEMERAL_DB: bool = os.getenv("ALLOW_EPHEMERAL_DB", "").strip().lower() in {"1", "true"}

DEFAULT_CORS_ORIGINS = [
    "https://not-defteri-zeta.vercel.app",
    "https://husoflix.github.io",
    "http://127.0.0.1:8000",
    "http://localhost:8000",
    "http://127.0.0.1:5500",
    "http://localhost:5500",
]

CORS_ORIGIN_REGEX: str = r"^https://not-defteri(-[a-z0-9-]+)?\.vercel\.app$"

_raw_cors = os.getenv("CORS_ORIGINS", "").strip()
if _raw_cors:
    CORS_ORIGINS: list[str] = [o.strip().rstrip("/") for o in _raw_cors.split(",") if o.strip()]
else:
    CORS_ORIGINS = list(DEFAULT_CORS_ORIGINS)

ARCHIVE_HOURS: int = 24
ARCHIVE_SWEEP_INTERVAL_SECONDS: int = 60
SESSION_TTL_DAYS: int = 90
SESSION_COOKIE_NAME: str = "ond_session"

FRONTEND_DIR: Path = BASE_DIR / "frontend"
