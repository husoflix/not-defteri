from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.db import Database
from app.events import broker
from app.schema import new_id, utc_now_iso
from app.security import SessionContext, get_current_session

router = APIRouter(prefix="/api/notes", tags=["notes"])


class NoteCreate(BaseModel):
    title: str | None = Field(default=None, max_length=120)
    content: str = Field(min_length=1, max_length=4000)
    is_pinned: bool = False


class NoteUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=120)
    content: str | None = Field(default=None, min_length=1, max_length=4000)
    is_pinned: bool | None = None


@router.get("")
async def list_notes(
    request: Request,
    session: SessionContext = Depends(get_current_session),
):
    db: Database = request.app.state.db
    rows = await db.fetchall(
        """
        SELECT
            n.id, n.title, n.content, n.is_pinned,
            n.created_by, cu.name AS author_name, cu.avatar_color AS author_color,
            n.updated_by, uu.name AS updated_by_name,
            n.created_at, n.updated_at
        FROM notes n
        JOIN users cu ON cu.id = n.created_by
        JOIN users uu ON uu.id = n.updated_by
        WHERE n.group_id = ?
        ORDER BY n.is_pinned DESC, n.updated_at DESC
        """,
        (session.group_id,),
    )
    return {"notes": rows}


@router.post("", status_code=201)
async def create_note(
    payload: NoteCreate,
    request: Request,
    session: SessionContext = Depends(get_current_session),
):
    db: Database = request.app.state.db
    content = payload.content.strip()
    if not content:
        raise HTTPException(status_code=400, detail="Not içeriği boş olamaz.")
    title = payload.title.strip() if payload.title else None
    note_id = new_id()
    now = utc_now_iso()

    await db.execute(
        """
        INSERT INTO notes
            (id, group_id, title, content, created_by, updated_by, is_pinned, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (note_id, session.group_id, title or None, content, session.user_id, session.user_id, 1 if payload.is_pinned else 0, now, now),
    )

    broker.publish(session.group_id, "notes_updated", {"action": "created", "note_id": note_id})
    return {
        "id": note_id,
        "title": title or None,
        "content": content,
        "is_pinned": 1 if payload.is_pinned else 0,
        "created_by": session.user_id,
        "author_name": session.user_name,
        "author_color": session.avatar_color,
        "updated_by": session.user_id,
        "updated_by_name": session.user_name,
        "created_at": now,
        "updated_at": now,
    }


@router.patch("/{note_id}")
async def update_note(
    note_id: str,
    payload: NoteUpdate,
    request: Request,
    session: SessionContext = Depends(get_current_session),
):
    db: Database = request.app.state.db
    existing = await db.fetchone(
        "SELECT * FROM notes WHERE id = ? AND group_id = ? LIMIT 1",
        (note_id, session.group_id),
    )
    if not existing:
        raise HTTPException(status_code=404, detail="Not bulunamadı.")

    new_title = (payload.title.strip() or None) if payload.title is not None else existing["title"]
    new_content = payload.content.strip() if payload.content is not None else existing["content"]
    if not new_content:
        raise HTTPException(status_code=400, detail="Not içeriği boş olamaz.")
    new_pinned = (1 if payload.is_pinned else 0) if payload.is_pinned is not None else existing["is_pinned"]
    now = utc_now_iso()

    await db.execute(
        """
        UPDATE notes
        SET title = ?, content = ?, is_pinned = ?, updated_by = ?, updated_at = ?
        WHERE id = ? AND group_id = ?
        """,
        (new_title, new_content, new_pinned, session.user_id, now, note_id, session.group_id),
    )

    broker.publish(session.group_id, "notes_updated", {"action": "updated", "note_id": note_id})
    return {
        "id": note_id,
        "title": new_title,
        "content": new_content,
        "is_pinned": new_pinned,
        "updated_at": now,
    }


@router.delete("/{note_id}")
async def delete_note(
    note_id: str,
    request: Request,
    session: SessionContext = Depends(get_current_session),
):
    db: Database = request.app.state.db
    existing = await db.fetchone(
        "SELECT id FROM notes WHERE id = ? AND group_id = ? LIMIT 1",
        (note_id, session.group_id),
    )
    if not existing:
        raise HTTPException(status_code=404, detail="Not bulunamadı.")

    await db.execute(
        "DELETE FROM notes WHERE id = ? AND group_id = ?",
        (note_id, session.group_id),
    )
    broker.publish(session.group_id, "notes_updated", {"action": "deleted", "note_id": note_id})
    return {"ok": True}
