from __future__ import annotations

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.db import Database
from app.events import broker
from app.finance import compute_monthly_summary, parse_tl_to_kurus, split_kurus
from app.queries import enrich_purchases, load_group_finance_data
from app.schema import new_id, utc_now_iso
from app.security import SessionContext, get_current_session

router = APIRouter(prefix="/api/purchases", tags=["purchases"])


class PurchaseCreate(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    total_tl: str | int | float
    paid_by: str | None = None
    participant_ids: list[str] = Field(min_length=1)
    shopping_item_ids: list[str] = Field(default_factory=list)
    item_prices: dict[str, str | int | float | None] = Field(default_factory=dict)
    notes: str | None = Field(default=None, max_length=500)
    purchased_at: str | None = None


def _normalize_timestamp(raw: str | None) -> str:
    if not raw or not raw.strip():
        return utc_now_iso()
    s = raw.strip()
    try:
        if len(s) == 10:
            # YYYY-MM-DD
            dt = datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=timezone.utc)
            now = datetime.now(timezone.utc)
            dt = dt.replace(hour=now.hour, minute=now.minute, second=now.second)
            return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return utc_now_iso()


@router.get("")
async def list_purchases(
    request: Request,
    year: int | None = Query(default=None),
    month: int | None = Query(default=None, ge=1, le=12),
    member_id: str | None = Query(default=None),
    q: str | None = Query(default=None),
    session: SessionContext = Depends(get_current_session),
):
    db: Database = request.app.state.db
    fdata = await load_group_finance_data(db, session.group_id)

    all_enriched = enrich_purchases(
        fdata["purchases"],
        fdata["participants"],
        fdata["items"],
        fdata["balances"]["member_map"],
    )

    available_months = sorted(
        {str(p["purchased_at"])[:7] for p in fdata["purchases"] if len(str(p["purchased_at"])) >= 7},
        reverse=True,
    )

    monthly_summary = compute_monthly_summary(
        year=year,
        month=month,
        members=fdata["members"],
        purchases=fdata["purchases"],
        participants=fdata["participants"],
        items=fdata["items"],
        overall_balances=fdata["balances"],
    )

    filtered = all_enriched
    if year and month:
        prefix = f"{year:04d}-{month:02d}"
        filtered = [p for p in filtered if str(p["purchased_at"]).startswith(prefix)]
    elif year:
        prefix = f"{year:04d}-"
        filtered = [p for p in filtered if str(p["purchased_at"]).startswith(prefix)]

    if member_id and member_id.strip():
        mid = member_id.strip()
        filtered = [
            p for p in filtered
            if p["paid_by"] == mid or any(pp["user_id"] == mid for pp in p["participants"])
        ]

    if q and q.strip():
        needle = q.strip().lower()
        filtered = [
            p for p in filtered
            if needle in p["title"].lower()
            or needle in (p.get("notes") or "").lower()
            or needle in p["payer_name"].lower()
            or any(needle in it["name"].lower() for it in p["items"])
        ]

    return {
        "purchases": filtered,
        "monthly_summary": monthly_summary,
        "available_months": available_months,
        "total_unpaid_debt_kurus": fdata["balances"]["total_unpaid_debt_kurus"],
    }


@router.post("", status_code=201)
async def create_purchase(
    payload: PurchaseCreate,
    request: Request,
    session: SessionContext = Depends(get_current_session),
):
    db: Database = request.app.state.db
    title = payload.title.strip()
    if not title:
        raise HTTPException(status_code=400, detail="Alışveriş başlığı boş olamaz.")

    try:
        total_kurus = parse_tl_to_kurus(payload.total_tl)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if total_kurus <= 0:
        raise HTTPException(status_code=400, detail="Toplam tutar 0'dan büyük olmalıdır.")

    paid_by = payload.paid_by.strip() if payload.paid_by else session.user_id

    # Verify payer and all participants belong to this group
    group_member_rows = await db.fetchall(
        "SELECT user_id FROM group_members WHERE group_id = ? AND is_active = 1",
        (session.group_id,),
    )
    valid_user_ids = {r["user_id"] for r in group_member_rows}
    if paid_by not in valid_user_ids:
        raise HTTPException(status_code=400, detail="Ödemeyi yapan kişi bu grubun aktif üyesi değil.")

    unique_participants = list(dict.fromkeys(pid.strip() for pid in payload.participant_ids if pid.strip()))
    if not unique_participants:
        raise HTTPException(status_code=400, detail="En az bir katılımcı seçilmelidir.")
    for uid in unique_participants:
        if uid not in valid_user_ids:
            raise HTTPException(status_code=400, detail="Seçilen katılımcılardan biri bu gruba ait değil.")

    shares = split_kurus(total_kurus, unique_participants, paid_by)

    # Validate linked shopping items if any
    linked_items: list[dict] = []
    for sid in dict.fromkeys(s.strip() for s in payload.shopping_item_ids if s.strip()):
        row = await db.fetchone(
            """
            SELECT id, name, quantity, description, status, checked_by, checked_at
            FROM shopping_items
            WHERE id = ? AND group_id = ? AND status IN ('active', 'checked')
            LIMIT 1
            """,
            (sid, session.group_id),
        )
        if not row:
            raise HTTPException(status_code=404, detail="Bağlanmak istenen ürün listede bulunamadı.")
        linked_items.append(row)

    purchase_id = new_id()
    now = utc_now_iso()
    purchased_at = _normalize_timestamp(payload.purchased_at)
    notes = payload.notes.strip() if payload.notes else None

    tx: list[tuple[str, tuple]] = [
        (
            """
            INSERT INTO purchases
                (id, group_id, title, total_kurus, paid_by, purchased_at, created_by, notes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (purchase_id, session.group_id, title, total_kurus, paid_by, purchased_at, session.user_id, notes or None, now),
        ),
        (
            """
            INSERT INTO expenses
                (id, group_id, purchase_id, title, amount_kurus, paid_by, expense_date, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (new_id(), session.group_id, purchase_id, title, total_kurus, paid_by, purchased_at, now),
        ),
    ]

    for uid, share_kurus in shares:
        tx.append(
            (
                "INSERT INTO purchase_participants (id, purchase_id, user_id, share_kurus) VALUES (?, ?, ?, ?)",
                (new_id(), purchase_id, uid, share_kurus),
            )
        )

    for item in linked_items:
        raw_price = payload.item_prices.get(item["id"])
        price_kurus: int | None = None
        if raw_price is not None and str(raw_price).strip() != "":
            try:
                price_kurus = parse_tl_to_kurus(raw_price)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=f"{item['name']} fiyatı geçersiz: {exc}") from exc

        buyer_id = paid_by
        tx.append(
            (
                """
                INSERT INTO purchase_items
                    (id, purchase_id, shopping_item_id, name, quantity, description, price_kurus, purchased_by, purchased_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_id(),
                    purchase_id,
                    item["id"],
                    item["name"],
                    item["quantity"],
                    item["description"],
                    price_kurus,
                    buyer_id,
                    purchased_at,
                ),
            )
        )
        tx.append(
            (
                """
                UPDATE shopping_items
                SET status = 'purchased',
                    purchase_id = ?,
                    checked_by = COALESCE(checked_by, ?),
                    checked_at = COALESCE(checked_at, ?),
                    updated_at = ?
                WHERE id = ? AND group_id = ?
                """,
                (purchase_id, paid_by, purchased_at, now, item["id"], session.group_id),
            )
        )

    await db.execute_tx(tx)
    broker.publish(session.group_id, "purchases_updated", {"action": "created", "purchase_id": purchase_id})
    broker.publish(session.group_id, "balances_updated", {"purchase_id": purchase_id})
    if linked_items:
        broker.publish(session.group_id, "shopping_updated", {"action": "completed", "purchase_id": purchase_id})

    return {
        "id": purchase_id,
        "title": title,
        "total_kurus": total_kurus,
        "paid_by": paid_by,
        "purchased_at": purchased_at,
        "shares": [{"user_id": u, "share_kurus": s} for u, s in shares],
        "linked_item_count": len(linked_items),
    }


@router.delete("/{purchase_id}")
async def delete_purchase(
    purchase_id: str,
    request: Request,
    session: SessionContext = Depends(get_current_session),
):
    db: Database = request.app.state.db
    existing = await db.fetchone(
        "SELECT id FROM purchases WHERE id = ? AND group_id = ? LIMIT 1",
        (purchase_id, session.group_id),
    )
    if not existing:
        raise HTTPException(status_code=404, detail="Alışveriş kaydı bulunamadı.")

    tx: list[tuple[str, tuple]] = [
        ("DELETE FROM purchase_participants WHERE purchase_id = ?", (purchase_id,)),
        ("DELETE FROM purchase_items WHERE purchase_id = ?", (purchase_id,)),
        ("DELETE FROM expenses WHERE purchase_id = ? AND group_id = ?", (purchase_id, session.group_id)),
        ("DELETE FROM shopping_items WHERE purchase_id = ? AND group_id = ?", (purchase_id, session.group_id)),
        ("DELETE FROM purchases WHERE id = ? AND group_id = ?", (purchase_id, session.group_id)),
    ]
    await db.execute_tx(tx)

    broker.publish(session.group_id, "purchases_updated", {"action": "deleted", "purchase_id": purchase_id})
    broker.publish(session.group_id, "balances_updated", {"purchase_id": purchase_id})
    broker.publish(session.group_id, "shopping_updated", {"action": "purchase_deleted"})
    return {"ok": True}
