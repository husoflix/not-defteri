from __future__ import annotations

import uuid
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field

from app.db import Database
from app.events import broker
from app.queries import DEFAULT_AVATAR_PALETTE, load_group_members, sanitize_avatar_color
from app.schema import new_id, utc_now_iso
from app.security import (
    SessionContext,
    clear_session_cookie,
    create_session,
    extract_candidate_tokens,
    get_current_session,
    hash_pin,
    hash_session_token,
    is_https_request,
    set_session_cookie,
    validate_pin,
    verify_pin,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    user_id: str
    group_id: str
    pin: str | None = None


class PinUpdateRequest(BaseModel):
    current_pin: str | None = None
    new_pin: str | None = None


class CreateGroupRequest(BaseModel):
    group_name: str = Field(min_length=2, max_length=60)
    member_names: list[str] = Field(min_length=1, max_length=12)


class JoinGroupRequest(BaseModel):
    invite_code: str = Field(min_length=3, max_length=32)
    name: str = Field(min_length=1, max_length=40)
    avatar_color: str | None = None


def _generate_invite_code() -> str:
    return f"GRP-{uuid.uuid4().hex[:6].upper()}"


@router.get("/profiles")
async def get_profiles(
    request: Request,
    invite_code: str | None = Query(default=None),
):
    db: Database = request.app.state.db
    if invite_code and invite_code.strip():
        group = await db.fetchone(
            "SELECT id, name, invite_code FROM groups WHERE UPPER(invite_code) = UPPER(?) LIMIT 1",
            (invite_code.strip(),),
        )
        if not group:
            raise HTTPException(status_code=404, detail="Davet kodu bulunamadı.")
    else:
        group = await db.fetchone(
            "SELECT id, name, invite_code FROM groups WHERE is_default = 1 LIMIT 1"
        )
        if not group:
            group = await db.fetchone("SELECT id, name, invite_code FROM groups ORDER BY created_at ASC LIMIT 1")
        if not group:
            raise HTTPException(status_code=404, detail="Kayıtlı grup bulunamadı.")

    members = await load_group_members(db, group["id"], include_inactive=False)
    profiles = [
        {
            "id": m["id"],
            "name": m["name"],
            "avatar_color": m["avatar_color"],
            "role": m["role"],
            "has_pin": bool(m["has_pin"]),
        }
        for m in members
    ]
    return {
        "group": {
            "id": group["id"],
            "name": group["name"],
            "invite_code": group["invite_code"],
        },
        "profiles": profiles,
    }


@router.get("/me")
async def get_me(session: SessionContext = Depends(get_current_session)):
    return {
        "user": {
            "id": session.user_id,
            "name": session.user_name,
            "avatar_color": session.avatar_color,
            "role": session.role,
            "has_pin": session.has_pin,
        },
        "group": {
            "id": session.group_id,
            "name": session.group_name,
            "invite_code": session.invite_code,
        },
    }


@router.post("/login")
async def login(payload: LoginRequest, request: Request, response: Response):
    db: Database = request.app.state.db
    row = await db.fetchone(
        """
        SELECT
            u.id,
            u.name,
            u.avatar_color,
            u.pin_hash,
            gm.group_id,
            gm.role,
            gm.is_active,
            g.name AS group_name,
            g.invite_code
        FROM group_members gm
        JOIN users u ON u.id = gm.user_id
        JOIN groups g ON g.id = gm.group_id
        WHERE gm.group_id = ? AND gm.user_id = ? AND gm.is_active = 1
        LIMIT 1
        """,
        (payload.group_id, payload.user_id),
    )
    if not row:
        raise HTTPException(status_code=404, detail="Profil bu grupta bulunamadı.")

    if row["pin_hash"]:
        if not payload.pin:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="PIN_REQUIRED",
            )
        if not verify_pin(payload.pin, row["pin_hash"]):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Girdiğin PIN hatalı.",
            )

    raw_token, _ = await create_session(db, row["id"], row["group_id"])
    set_session_cookie(response, raw_token, is_https=is_https_request(request))
    return {
        "user": {
            "id": row["id"],
            "name": row["name"],
            "avatar_color": row["avatar_color"],
            "role": row["role"],
            "has_pin": bool(row["pin_hash"]),
        },
        "group": {
            "id": row["group_id"],
            "name": row["group_name"],
            "invite_code": row["invite_code"],
        },
        "token": raw_token,
    }


@router.post("/logout")
async def logout(request: Request, response: Response):
    db: Database = request.app.state.db
    for raw_token in extract_candidate_tokens(request):
        await db.execute("DELETE FROM sessions WHERE token_hash = ?", (hash_session_token(raw_token),))
    clear_session_cookie(response, is_https=is_https_request(request))
    return {"ok": True}


@router.post("/pin")
async def update_pin(
    payload: PinUpdateRequest,
    request: Request,
    session: SessionContext = Depends(get_current_session),
):
    db: Database = request.app.state.db
    user = await db.fetchone("SELECT pin_hash FROM users WHERE id = ?", (session.user_id,))
    if not user:
        raise HTTPException(status_code=404, detail="Kullanıcı bulunamadı.")

    if user["pin_hash"]:
        if not payload.current_pin or not verify_pin(payload.current_pin, user["pin_hash"]):
            raise HTTPException(status_code=403, detail="Mevcut PIN hatalı.")

    if payload.new_pin is None or payload.new_pin.strip() == "":
        await db.execute("UPDATE users SET pin_hash = NULL WHERE id = ?", (session.user_id,))
        broker.publish(session.group_id, "members_updated", {})
        return {"has_pin": False}

    try:
        validate_pin(payload.new_pin)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    new_hash = hash_pin(payload.new_pin)
    await db.execute("UPDATE users SET pin_hash = ? WHERE id = ?", (new_hash, session.user_id))
    broker.publish(session.group_id, "members_updated", {})
    return {"has_pin": True}


@router.post("/groups", status_code=201)
async def create_group(payload: CreateGroupRequest, request: Request, response: Response):
    db: Database = request.app.state.db
    clean_names = [n.strip() for n in payload.member_names if n.strip()]
    if not clean_names:
        raise HTTPException(status_code=400, detail="En az bir kişi adı girilmelidir.")

    group_name = payload.group_name.strip()
    invite_code = _generate_invite_code()
    now = utc_now_iso()
    group_id = new_id()

    tx: list[tuple[str, tuple]] = [
        (
            "INSERT INTO groups (id, name, invite_code, is_default, created_at) VALUES (?, ?, ?, 0, ?)",
            (group_id, group_name, invite_code, now),
        )
    ]

    first_user: dict | None = None
    for idx, name in enumerate(clean_names):
        uid = new_id()
        color = DEFAULT_AVATAR_PALETTE[idx % len(DEFAULT_AVATAR_PALETTE)]
        role = "admin" if idx == 0 else "member"
        tx.append(
            (
                "INSERT INTO users (id, name, avatar_color, pin_hash, created_at) VALUES (?, ?, ?, NULL, ?)",
                (uid, name, color, now),
            )
        )
        tx.append(
            (
                "INSERT INTO group_members (id, group_id, user_id, role, is_active, joined_at) VALUES (?, ?, ?, ?, 1, ?)",
                (new_id(), group_id, uid, role, now),
            )
        )
        if first_user is None:
            first_user = {"id": uid, "name": name, "avatar_color": color, "role": role, "has_pin": False}

    await db.execute_tx(tx)
    assert first_user is not None
    raw_token, _ = await create_session(db, first_user["id"], group_id)
    set_session_cookie(response, raw_token, is_https=is_https_request(request))
    return {
        "user": first_user,
        "group": {"id": group_id, "name": group_name, "invite_code": invite_code},
        "token": raw_token,
    }


@router.post("/join", status_code=201)
async def join_group(payload: JoinGroupRequest, request: Request, response: Response):
    db: Database = request.app.state.db
    group = await db.fetchone(
        "SELECT id, name, invite_code FROM groups WHERE UPPER(invite_code) = UPPER(?) LIMIT 1",
        (payload.invite_code.strip(),),
    )
    if not group:
        raise HTTPException(status_code=404, detail="Geçersiz davet kodu.")

    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="İsim boş olamaz.")

    existing_count_row = await db.fetchone(
        "SELECT COUNT(*) AS cnt FROM group_members WHERE group_id = ?",
        (group["id"],),
    )
    idx = int(existing_count_row["cnt"]) if existing_count_row else 0
    color = sanitize_avatar_color(payload.avatar_color, idx)
    now = utc_now_iso()
    uid = new_id()

    await db.execute_tx(
        [
            (
                "INSERT INTO users (id, name, avatar_color, pin_hash, created_at) VALUES (?, ?, ?, NULL, ?)",
                (uid, name, color, now),
            ),
            (
                "INSERT INTO group_members (id, group_id, user_id, role, is_active, joined_at) VALUES (?, ?, ?, 'member', 1, ?)",
                (new_id(), group["id"], uid, now),
            ),
        ]
    )

    raw_token, _ = await create_session(db, uid, group["id"])
    set_session_cookie(response, raw_token, is_https=is_https_request(request))
    broker.publish(group["id"], "members_updated", {"joined_user": name})
    return {
        "user": {"id": uid, "name": name, "avatar_color": color, "role": "member", "has_pin": False},
        "group": {"id": group["id"], "name": group["name"], "invite_code": group["invite_code"]},
        "token": raw_token,
    }
