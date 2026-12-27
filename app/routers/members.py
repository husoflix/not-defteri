from __future__ import annotations

import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.db import Database
from app.events import broker
from app.queries import enrich_purchases, load_group_finance_data, sanitize_avatar_color
from app.schema import new_id, utc_now_iso
from app.security import SessionContext, get_current_session

router = APIRouter(prefix="/api", tags=["members"])


class MemberCreate(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    avatar_color: str | None = None


class MemberUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=40)
    avatar_color: str | None = None


class GroupUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=60)
    regenerate_invite_code: bool = False


@router.get("/members")
async def list_members(
    request: Request,
    session: SessionContext = Depends(get_current_session),
):
    db: Database = request.app.state.db
    fdata = await load_group_finance_data(db, session.group_id)
    group = await db.fetchone(
        "SELECT id, name, invite_code, created_at FROM groups WHERE id = ? LIMIT 1",
        (session.group_id,),
    )
    active = [s for s in fdata["balances"]["member_summaries"] if s["is_active"] == 1]
    inactive = [s for s in fdata["balances"]["member_summaries"] if s["is_active"] != 1]
    return {
        "group": group,
        "members": active,
        "inactive_members": inactive,
    }


@router.get("/members/{user_id}/profile")
async def get_member_profile(
    user_id: str,
    request: Request,
    session: SessionContext = Depends(get_current_session),
):
    db: Database = request.app.state.db
    exists = await db.fetchone(
        "SELECT user_id FROM group_members WHERE group_id = ? AND user_id = ? LIMIT 1",
        (session.group_id, user_id),
    )
    if not exists:
        raise HTTPException(status_code=404, detail="Kişi bu grupta bulunamadı.")

    fdata = await load_group_finance_data(db, session.group_id)
    member_map = fdata["balances"]["member_map"]
    summary = member_map.get(user_id)
    if not summary:
        raise HTTPException(status_code=404, detail="Profil bulunamadı.")

    now = datetime.now(timezone.utc)
    month_prefix = f"{now.year:04d}-{now.month:02d}"
    this_month_spent_kurus = sum(
        int(p["total_kurus"])
        for p in fdata["purchases"]
        if p["paid_by"] == user_id and str(p["purchased_at"]).startswith(month_prefix)
    )
    my_purchase_ids = {p["id"] for p in fdata["purchases"] if str(p["purchased_at"]).startswith(month_prefix)}
    this_month_share_kurus = sum(
        int(pp["share_kurus"])
        for pp in fdata["participants"]
        if pp["user_id"] == user_id and pp["purchase_id"] in my_purchase_ids
    )

    pending_payments = [
        d for d in fdata["balances"]["pairwise_debts"]
        if d["from_user_id"] == user_id or d["to_user_id"] == user_id
    ]

    user_purchases = [p for p in fdata["purchases"] if p["paid_by"] == user_id][:10]
    recent_purchases = enrich_purchases(user_purchases, fdata["participants"], fdata["items"], member_map)

    return {
        "member": summary,
        "this_month_spent_kurus": this_month_spent_kurus,
        "this_month_share_kurus": this_month_share_kurus,
        "pending_payments": pending_payments,
        "recent_purchases": recent_purchases,
    }


@router.post("/members", status_code=201)
async def add_member(
    payload: MemberCreate,
    request: Request,
    session: SessionContext = Depends(get_current_session),
):
    db: Database = request.app.state.db
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Kişi adı boş olamaz.")

    count_row = await db.fetchone(
        "SELECT COUNT(*) AS cnt FROM group_members WHERE group_id = ?",
        (session.group_id,),
    )
    idx = int(count_row["cnt"]) if count_row else 0
    color = sanitize_avatar_color(payload.avatar_color, idx)
    uid = new_id()
    now = utc_now_iso()

    await db.execute_tx(
        [
            (
                "INSERT INTO users (id, name, avatar_color, pin_hash, created_at) VALUES (?, ?, ?, NULL, ?)",
                (uid, name, color, now),
            ),
            (
                "INSERT INTO group_members (id, group_id, user_id, role, is_active, joined_at) VALUES (?, ?, ?, 'member', 1, ?)",
                (new_id(), session.group_id, uid, now),
            ),
        ]
    )

    broker.publish(session.group_id, "members_updated", {"action": "added", "user_id": uid})
    return {
        "id": uid,
        "name": name,
        "avatar_color": color,
        "role": "member",
        "is_active": 1,
        "has_pin": False,
    }


@router.patch("/members/{user_id}")
async def update_member(
    user_id: str,
    payload: MemberUpdate,
    request: Request,
    session: SessionContext = Depends(get_current_session),
):
    db: Database = request.app.state.db
    existing = await db.fetchone(
        """
        SELECT u.id, u.name, u.avatar_color
        FROM group_members gm
        JOIN users u ON u.id = gm.user_id
        WHERE gm.group_id = ? AND gm.user_id = ?
        LIMIT 1
        """,
        (session.group_id, user_id),
    )
    if not existing:
        raise HTTPException(status_code=404, detail="Kişi bu grupta bulunamadı.")

    new_name = payload.name.strip() if payload.name is not None else existing["name"]
    if not new_name:
        raise HTTPException(status_code=400, detail="Kişi adı boş olamaz.")

    new_color = sanitize_avatar_color(payload.avatar_color) if payload.avatar_color else existing["avatar_color"]

    await db.execute(
        "UPDATE users SET name = ?, avatar_color = ? WHERE id = ?",
        (new_name, new_color, user_id),
    )
    broker.publish(session.group_id, "members_updated", {"action": "updated", "user_id": user_id})
    return {"id": user_id, "name": new_name, "avatar_color": new_color}


@router.delete("/members/{user_id}")
async def remove_member(
    user_id: str,
    request: Request,
    session: SessionContext = Depends(get_current_session),
):
    db: Database = request.app.state.db
    existing = await db.fetchone(
        "SELECT id, is_active FROM group_members WHERE group_id = ? AND user_id = ? LIMIT 1",
        (session.group_id, user_id),
    )
    if not existing:
        raise HTTPException(status_code=404, detail="Kişi bu grupta bulunamadı.")

    active_count_row = await db.fetchone(
        "SELECT COUNT(*) AS cnt FROM group_members WHERE group_id = ? AND is_active = 1",
        (session.group_id,),
    )
    if int((active_count_row or {}).get("cnt") or 0) <= 1 and existing["is_active"] == 1:
        raise HTTPException(status_code=400, detail="Gruptaki son aktif kişi silinemez.")

    await db.execute_tx(
        [
            ("UPDATE group_members SET is_active = 0 WHERE group_id = ? AND user_id = ?", (session.group_id, user_id)),
            ("DELETE FROM sessions WHERE group_id = ? AND user_id = ?", (session.group_id, user_id)),
        ]
    )
    broker.publish(session.group_id, "members_updated", {"action": "removed", "user_id": user_id})
    return {"ok": True}


@router.patch("/group")
async def update_group(
    payload: GroupUpdate,
    request: Request,
    session: SessionContext = Depends(get_current_session),
):
    db: Database = request.app.state.db
    group = await db.fetchone("SELECT id, name, invite_code FROM groups WHERE id = ? LIMIT 1", (session.group_id,))
    if not group:
        raise HTTPException(status_code=404, detail="Grup bulunamadı.")

    new_name = payload.name.strip() if payload.name is not None else group["name"]
    new_code = f"GRP-{uuid.uuid4().hex[:6].upper()}" if payload.regenerate_invite_code else group["invite_code"]

    await db.execute(
        "UPDATE groups SET name = ?, invite_code = ? WHERE id = ?",
        (new_name, new_code, session.group_id),
    )
    broker.publish(session.group_id, "members_updated", {"action": "group_updated"})
    return {"id": session.group_id, "name": new_name, "invite_code": new_code}
