from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from app import config
from app.archive import sweep_expired_shopping_items
from app.db import Database
from app.events import broker
from app.finance import compute_monthly_summary
from app.queries import enrich_purchases, load_group_finance_data
from app.security import SessionContext, get_current_session

router = APIRouter(prefix="/api", tags=["dashboard"])


@router.get("/dashboard")
async def get_dashboard(
    request: Request,
    session: SessionContext = Depends(get_current_session),
):
    db: Database = request.app.state.db
    await sweep_expired_shopping_items(db, group_id=session.group_id)

    counts_row = await db.fetchone(
        """
        SELECT
            SUM(CASE WHEN status = 'active' THEN 1 ELSE 0 END) AS active_count,
            SUM(CASE WHEN status = 'checked' THEN 1 ELSE 0 END) AS checked_count,
            SUM(CASE WHEN status = 'archived' THEN 1 ELSE 0 END) AS archived_count
        FROM shopping_items
        WHERE group_id = ?
        """,
        (session.group_id,),
    )
    active_count = int((counts_row or {}).get("active_count") or 0)
    checked_count = int((counts_row or {}).get("checked_count") or 0)
    archived_count = int((counts_row or {}).get("archived_count") or 0)

    fdata = await load_group_finance_data(db, session.group_id)
    now = datetime.now(timezone.utc)
    monthly = compute_monthly_summary(
        year=now.year,
        month=now.month,
        members=fdata["members"],
        purchases=fdata["purchases"],
        participants=fdata["participants"],
        items=fdata["items"],
        overall_balances=fdata["balances"],
    )

    my_summary = fdata["balances"]["member_map"].get(session.user_id, {})
    recent_purchases = enrich_purchases(
        fdata["purchases"][:5],
        fdata["participants"],
        fdata["items"],
        fdata["balances"]["member_map"],
    )

    recent_notes = await db.fetchall(
        """
        SELECT
            n.id, n.title, n.content, n.is_pinned, n.created_at, n.updated_at,
            n.created_by, u.name AS author_name, u.avatar_color AS author_color
        FROM notes n
        JOIN users u ON u.id = n.created_by
        WHERE n.group_id = ?
        ORDER BY n.is_pinned DESC, n.updated_at DESC
        LIMIT 5
        """,
        (session.group_id,),
    )

    return {
        "active_shopping_count": active_count,
        "checked_shopping_count": checked_count,
        "archived_shopping_count": archived_count,
        "current_year": now.year,
        "current_month": now.month,
        "current_month_spent_kurus": monthly["total_spent_kurus"],
        "current_month_per_person_kurus": monthly["per_person_avg_kurus"],
        "total_unpaid_debt_kurus": fdata["balances"]["total_unpaid_debt_kurus"],
        "my_remaining_debt_kurus": int(my_summary.get("remaining_debt_kurus", 0)),
        "my_remaining_receivable_kurus": int(my_summary.get("remaining_receivable_kurus", 0)),
        "recent_purchases": recent_purchases,
        "recent_notes": recent_notes,
        "pairwise_debts": fdata["balances"]["pairwise_debts"],
    }


@router.get("/events")
async def stream_events(
    request: Request,
    session: SessionContext = Depends(get_current_session),
):
    if config.IS_SERVERLESS:
        async def poll_mode_generator():
            yield 'event: connected\ndata: {"ok": true, "mode": "poll"}\n\n'

        return StreamingResponse(
            poll_mode_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    group_id = session.group_id
    queue = broker.subscribe(group_id)

    async def event_generator():
        try:
            yield 'event: connected\ndata: {"ok": true, "mode": "sse"}\n\n'
            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=25.0)
                    yield msg
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
        finally:
            broker.unsubscribe(group_id, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
