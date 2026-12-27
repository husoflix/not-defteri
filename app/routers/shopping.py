from __future__ import annotations

from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app import config
from app.archive import sweep_expired_shopping_items
from app.db import Database
from app.events import broker
from app.schema import new_id, utc_now_iso
from app.security import SessionContext, get_current_session

router = APIRouter(prefix="/api/shopping-items", tags=["shopping"])


class ShoppingItemCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    quantity: str | None = Field(default=None, max_length=60)
    description: str | None = Field(default=None, max_length=300)


class ShoppingItemUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    quantity: str | None = Field(default=None, max_length=60)
    description: str | None = Field(default=None, max_length=300)


def _compute_expires_at(created_at_iso: str) -> str:
    try:
        dt = datetime.fromisoformat(created_at_iso.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return (dt + timedelta(hours=config.ARCHIVE_HOURS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return created_at_iso


@router.get("")
async def list_shopping_items(
    request: Request,
    session: SessionContext = Depends(get_current_session),
):
    db: Database = request.app.state.db
    await sweep_expired_shopping_items(db, group_id=session.group_id)

    rows = await db.fetchall(
        """
        SELECT
            s.id,
            s.name,
            s.quantity,
            s.description,
            s.status,
            s.created_by,
            cu.name AS created_by_name,
            cu.avatar_color AS created_by_color,
            s.checked_by,
            chu.name AS checked_by_name,
            chu.avatar_color AS checked_by_color,
            s.checked_at,
            s.archived_at,
            s.purchase_id,
            s.created_at,
            s.updated_at
        FROM shopping_items s
        JOIN users cu ON cu.id = s.created_by
        LEFT JOIN users chu ON chu.id = s.checked_by
        WHERE s.group_id = ? AND s.status IN ('active', 'checked', 'archived')
        ORDER BY s.created_at DESC
        """,
        (session.group_id,),
    )

    active: list[dict] = []
    checked: list[dict] = []
    archived: list[dict] = []
    for r in rows:
        item = dict(r)
        item["expires_at"] = _compute_expires_at(item["created_at"])
        if item["status"] == "active":
            active.append(item)
        elif item["status"] == "checked":
            checked.append(item)
        elif item["status"] == "archived":
            archived.append(item)

    return {
        "active": active,
        "checked": checked,
        "archived": archived,
    }


@router.post("", status_code=201)
async def create_shopping_item(
    payload: ShoppingItemCreate,
    request: Request,
    session: SessionContext = Depends(get_current_session),
):
    db: Database = request.app.state.db
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Ürün adı boş olamaz.")

    qty = payload.quantity.strip() if payload.quantity else None
    desc = payload.description.strip() if payload.description else None
    item_id = new_id()
    now = utc_now_iso()

    await db.execute(
        """
        INSERT INTO shopping_items
            (id, group_id, name, quantity, description, created_by, status, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?)
        """,
        (item_id, session.group_id, name, qty or None, desc or None, session.user_id, now, now),
    )

    broker.publish(session.group_id, "shopping_updated", {"action": "created", "item_id": item_id})
    return {
        "id": item_id,
        "name": name,
        "quantity": qty or None,
        "description": desc or None,
        "status": "active",
        "created_by": session.user_id,
        "created_by_name": session.user_name,
        "created_by_color": session.avatar_color,
        "checked_by": None,
        "checked_by_name": None,
        "checked_at": None,
        "archived_at": None,
        "created_at": now,
        "updated_at": now,
        "expires_at": _compute_expires_at(now),
    }


@router.patch("/{item_id}")
async def update_shopping_item(
    item_id: str,
    payload: ShoppingItemUpdate,
    request: Request,
    session: SessionContext = Depends(get_current_session),
):
    db: Database = request.app.state.db
    existing = await db.fetchone(
        "SELECT * FROM shopping_items WHERE id = ? AND group_id = ? LIMIT 1",
        (item_id, session.group_id),
    )
    if not existing:
        raise HTTPException(status_code=404, detail="Ürün bulunamadı.")
    if existing["status"] == "purchased":
        raise HTTPException(status_code=400, detail="Satın alınmış ürün buradan düzenlenemez.")

    new_name = payload.name.strip() if payload.name is not None else existing["name"]
    if not new_name:
        raise HTTPException(status_code=400, detail="Ürün adı boş olamaz.")

    new_qty = (payload.quantity.strip() or None) if payload.quantity is not None else existing["quantity"]
    new_desc = (payload.description.strip() or None) if payload.description is not None else existing["description"]
    now = utc_now_iso()

    await db.execute(
        """
        UPDATE shopping_items
        SET name = ?, quantity = ?, description = ?, updated_at = ?
        WHERE id = ? AND group_id = ?
        """,
        (new_name, new_qty, new_desc, now, item_id, session.group_id),
    )
    broker.publish(session.group_id, "shopping_updated", {"action": "updated", "item_id": item_id})
    return {"id": item_id, "name": new_name, "quantity": new_qty, "description": new_desc, "updated_at": now}


@router.post("/{item_id}/toggle-check")
async def toggle_check_shopping_item(
    item_id: str,
    request: Request,
    session: SessionContext = Depends(get_current_session),
):
    db: Database = request.app.state.db
    existing = await db.fetchone(
        "SELECT id, status FROM shopping_items WHERE id = ? AND group_id = ? LIMIT 1",
        (item_id, session.group_id),
    )
    if not existing:
        raise HTTPException(status_code=404, detail="Ürün bulunamadı.")
    if existing["status"] not in ("active", "checked"):
        raise HTTPException(status_code=400, detail="Bu ürün işaretlenemez.")

    now = utc_now_iso()
    if existing["status"] == "active":
        await db.execute(
            """
            UPDATE shopping_items
            SET status = 'checked', checked_by = ?, checked_at = ?, updated_at = ?
            WHERE id = ? AND group_id = ?
            """,
            (session.user_id, now, now, item_id, session.group_id),
        )
        new_status = "checked"
    else:
        await db.execute(
            """
            UPDATE shopping_items
            SET status = 'active', checked_by = NULL, checked_at = NULL, updated_at = ?
            WHERE id = ? AND group_id = ?
            """,
            (now, item_id, session.group_id),
        )
        new_status = "active"

    broker.publish(session.group_id, "shopping_updated", {"action": "toggled", "item_id": item_id, "status": new_status})
    return {"id": item_id, "status": new_status, "checked_at": now if new_status == "checked" else None}


@router.post("/{item_id}/restore")
async def restore_shopping_item(
    item_id: str,
    request: Request,
    session: SessionContext = Depends(get_current_session),
):
    db: Database = request.app.state.db
    existing = await db.fetchone(
        "SELECT id, status FROM shopping_items WHERE id = ? AND group_id = ? LIMIT 1",
        (item_id, session.group_id),
    )
    if not existing:
        raise HTTPException(status_code=404, detail="Ürün bulunamadı.")
    if existing["status"] != "archived":
        raise HTTPException(status_code=400, detail="Sadece arşivlenmiş ürünler geri alınabilir.")

    now = utc_now_iso()
    await db.execute(
        """
        UPDATE shopping_items
        SET status = 'active', archived_at = NULL, checked_by = NULL, checked_at = NULL,
            created_at = ?, updated_at = ?
        WHERE id = ? AND group_id = ?
        """,
        (now, now, item_id, session.group_id),
    )
    broker.publish(session.group_id, "shopping_updated", {"action": "restored", "item_id": item_id})
    return {"id": item_id, "status": "active", "created_at": now, "expires_at": _compute_expires_at(now)}


@router.delete("/{item_id}")
async def delete_shopping_item(
    item_id: str,
    request: Request,
    session: SessionContext = Depends(get_current_session),
):
    db: Database = request.app.state.db
    existing = await db.fetchone(
        "SELECT id FROM shopping_items WHERE id = ? AND group_id = ? LIMIT 1",
        (item_id, session.group_id),
    )
    if not existing:
        raise HTTPException(status_code=404, detail="Ürün bulunamadı.")

    await db.execute(
        "DELETE FROM shopping_items WHERE id = ? AND group_id = ?",
        (item_id, session.group_id),
    )
    broker.publish(session.group_id, "shopping_updated", {"action": "deleted", "item_id": item_id})
    return {"ok": True}
