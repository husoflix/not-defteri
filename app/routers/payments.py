from __future__ import annotations

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.db import Database
from app.events import broker
from app.finance import parse_tl_to_kurus
from app.queries import load_group_finance_data
from app.schema import new_id, utc_now_iso
from app.security import SessionContext, get_current_session

router = APIRouter(prefix="/api/payments", tags=["payments"])


class PaymentCreate(BaseModel):
    from_user_id: str
    to_user_id: str
    amount_tl: str | int | float
    note: str | None = Field(default=None, max_length=250)
    paid_at: str | None = None


def _normalize_date(raw: str | None) -> str:
    if not raw or not raw.strip():
        return utc_now_iso()
    s = raw.strip()
    try:
        if len(s) == 10:
            dt = datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=timezone.utc)
            now = datetime.now(timezone.utc)
            return dt.replace(hour=now.hour, minute=now.minute, second=now.second).strftime("%Y-%m-%dT%H:%M:%SZ")
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return utc_now_iso()


@router.get("")
async def get_payments_and_balances(
    request: Request,
    session: SessionContext = Depends(get_current_session),
):
    db: Database = request.app.state.db
    fdata = await load_group_finance_data(db, session.group_id)
    member_map = fdata["balances"]["member_map"]

    enriched_payments = []
    for pay in fdata["payments"]:
        sender = member_map.get(pay["from_user_id"], {"name": "Bilinmeyen", "avatar_color": "#48A6B8"})
        receiver = member_map.get(pay["to_user_id"], {"name": "Bilinmeyen", "avatar_color": "#48A6B8"})
        enriched_payments.append(
            {
                "id": pay["id"],
                "from_user_id": pay["from_user_id"],
                "from_user_name": sender["name"],
                "from_avatar_color": sender["avatar_color"],
                "to_user_id": pay["to_user_id"],
                "to_user_name": receiver["name"],
                "to_avatar_color": receiver["avatar_color"],
                "amount_kurus": int(pay["amount_kurus"]),
                "note": pay["note"],
                "paid_at": pay["paid_at"],
                "created_at": pay["created_at"],
            }
        )

    # Show active members + any inactive members who still have non-zero balance/activity
    summaries = [
        s for s in fdata["balances"]["member_summaries"]
        if s["is_active"] == 1
        or s["remaining_debt_kurus"] > 0
        or s["remaining_receivable_kurus"] > 0
        or s["total_spent_kurus"] > 0
    ]

    return {
        "member_summaries": summaries,
        "pairwise_debts": fdata["balances"]["pairwise_debts"],
        "payments": enriched_payments,
        "total_unpaid_debt_kurus": fdata["balances"]["total_unpaid_debt_kurus"],
    }


@router.post("", status_code=201)
async def create_payment(
    payload: PaymentCreate,
    request: Request,
    session: SessionContext = Depends(get_current_session),
):
    db: Database = request.app.state.db
    from_id = payload.from_user_id.strip()
    to_id = payload.to_user_id.strip()
    if from_id == to_id:
        raise HTTPException(status_code=400, detail="Ödeme yapan ve alan kişi aynı olamaz.")

    try:
        amount_kurus = parse_tl_to_kurus(payload.amount_tl)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if amount_kurus <= 0:
        raise HTTPException(status_code=400, detail="Ödeme tutarı 0'dan büyük olmalıdır.")

    rows = await db.fetchall(
        "SELECT user_id FROM group_members WHERE group_id = ?",
        (session.group_id,),
    )
    group_user_ids = {r["user_id"] for r in rows}
    if from_id not in group_user_ids or to_id not in group_user_ids:
        raise HTTPException(status_code=400, detail="Seçilen kişiler bu gruba ait değil.")

    payment_id = new_id()
    now = utc_now_iso()
    paid_at = _normalize_date(payload.paid_at)
    note = payload.note.strip() if payload.note else None

    await db.execute(
        """
        INSERT INTO payments
            (id, group_id, from_user_id, to_user_id, amount_kurus, note, paid_at, created_by, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (payment_id, session.group_id, from_id, to_id, amount_kurus, note or None, paid_at, session.user_id, now),
    )

    broker.publish(session.group_id, "balances_updated", {"action": "payment_created", "payment_id": payment_id})
    return {
        "id": payment_id,
        "from_user_id": from_id,
        "to_user_id": to_id,
        "amount_kurus": amount_kurus,
        "note": note or None,
        "paid_at": paid_at,
    }


@router.delete("/{payment_id}")
async def delete_payment(
    payment_id: str,
    request: Request,
    session: SessionContext = Depends(get_current_session),
):
    db: Database = request.app.state.db
    existing = await db.fetchone(
        "SELECT id FROM payments WHERE id = ? AND group_id = ? LIMIT 1",
        (payment_id, session.group_id),
    )
    if not existing:
        raise HTTPException(status_code=404, detail="Ödeme kaydı bulunamadı.")

    await db.execute(
        "DELETE FROM payments WHERE id = ? AND group_id = ?",
        (payment_id, session.group_id),
    )
    broker.publish(session.group_id, "balances_updated", {"action": "payment_deleted", "payment_id": payment_id})
    return {"ok": True}
