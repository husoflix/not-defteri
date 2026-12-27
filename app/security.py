from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request, Response, status

from app import config
from app.db import Database

PIN_PATTERN = re.compile(r"^\d{4}$")


def validate_pin(pin: str) -> str:
    cleaned = pin.strip()
    if not PIN_PATTERN.match(cleaned):
        raise ValueError("PIN tam olarak 4 rakamdan oluşmalıdır.")
    return cleaned


def hash_pin(pin: str) -> str:
    cleaned = validate_pin(pin)
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", cleaned.encode("utf-8"), salt, 120_000)
    return f"pbkdf2_sha256$120000${salt.hex()}${digest.hex()}"


def verify_pin(pin: str, stored: str | None) -> bool:
    if not stored:
        return True
    if not pin:
        return False
    parts = stored.split("$")
    if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
        return False
    try:
        iters = int(parts[1])
        salt = bytes.fromhex(parts[2])
        expected = bytes.fromhex(parts[3])
    except ValueError:
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", pin.strip().encode("utf-8"), salt, iters)
    return hmac.compare_digest(candidate, expected)


def hash_session_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


@dataclass
class SessionContext:
    token_hash: str
    user_id: str
    group_id: str
    group_name: str
    invite_code: str
    user_name: str
    avatar_color: str
    role: str
    has_pin: bool


async def create_session(db: Database, user_id: str, group_id: str) -> tuple[str, str]:
    raw_token = secrets.token_urlsafe(32)
    token_hash = hash_session_token(raw_token)
    now_dt = datetime.now(timezone.utc)
    expires_dt = now_dt + timedelta(days=config.SESSION_TTL_DAYS)
    now_iso = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    expires_iso = expires_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    await db.execute(
        "INSERT INTO sessions (token_hash, user_id, group_id, created_at, expires_at) VALUES (?, ?, ?, ?, ?)",
        (token_hash, user_id, group_id, now_iso, expires_iso),
    )
    return raw_token, expires_iso


def set_session_cookie(response: Response, raw_token: str) -> None:
    response.set_cookie(
        key=config.SESSION_COOKIE_NAME,
        value=raw_token,
        httponly=True,
        samesite="lax",
        path="/",
        max_age=config.SESSION_TTL_DAYS * 86400,
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=config.SESSION_COOKIE_NAME, path="/")


def extract_raw_token(request: Request) -> str | None:
    token = request.cookies.get(config.SESSION_COOKIE_NAME)
    if token:
        return token
    header_token = request.headers.get("X-Session-Token")
    if header_token:
        return header_token.strip()
    return None


async def get_current_session(request: Request) -> SessionContext:
    db: Database = request.app.state.db
    raw_token = extract_raw_token(request)
    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Oturum bulunamadı. Lütfen profilini seç.",
        )

    token_hash = hash_session_token(raw_token)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    row = await db.fetchone(
        """
        SELECT
            s.token_hash,
            s.user_id,
            s.group_id,
            s.expires_at,
            u.name AS user_name,
            u.avatar_color,
            u.pin_hash,
            g.name AS group_name,
            g.invite_code,
            gm.role,
            gm.is_active
        FROM sessions s
        JOIN users u ON u.id = s.user_id
        JOIN groups g ON g.id = s.group_id
        JOIN group_members gm ON gm.group_id = s.group_id AND gm.user_id = s.user_id
        WHERE s.token_hash = ?
        LIMIT 1
        """,
        (token_hash,),
    )

    if not row or row["expires_at"] <= now_iso or row["is_active"] != 1:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Oturum geçersiz veya süresi dolmuş. Lütfen tekrar giriş yap.",
        )

    return SessionContext(
        token_hash=row["token_hash"],
        user_id=row["user_id"],
        group_id=row["group_id"],
        group_name=row["group_name"],
        invite_code=row["invite_code"],
        user_name=row["user_name"],
        avatar_color=row["avatar_color"],
        role=row["role"],
        has_pin=bool(row["pin_hash"]),
    )
