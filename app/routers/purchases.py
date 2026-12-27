from __future__ import annotations

from collections import defaultdict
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
    merge_same_day: bool = True


class PurchaseUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    total_tl: str | int | float | None = None
    paid_by: str | None = None
    participant_ids: list[str] | None = None
    notes: str | None = Field(default=None, max_length=500)
    purchased_at: str | None = None


class PurchaseItemUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    quantity: str | None = Field(default=None, max_length=60)
    description: str | None = Field(default=None, max_length=300)
    price_tl: str | int | float | None = None
    adjust_purchase_total: bool = True


class MergeDayRequest(BaseModel):
    date: str = Field(min_length=10, max_length=10)


def _normalize_timestamp(raw: str | None) -> str:
    if not raw or not raw.strip():
        return utc_now_iso()
    s = raw.strip()
    try:
        if len(s) == 10:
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


def _build_daily_groups(purchases: list[dict]) -> list[dict]:
    by_day: dict[str, list[dict]] = defaultdict(list)
    for p in purchases:
        day_key = str(p.get("purchased_at") or "")[:10] or "unknown"
        by_day[day_key].append(p)

    groups: list[dict] = []
    for day_key in sorted(by_day.keys(), reverse=True):
        day_purchases = by_day[day_key]
        buckets: dict[tuple[str, tuple[str, ...]], int] = defaultdict(int)
        for p in day_purchases:
            part_key = tuple(sorted(pp["user_id"] for pp in p.get("participants", [])))
            buckets[(p["paid_by"], part_key)] += 1
        can_merge = any(cnt >= 2 for cnt in buckets.values())
        groups.append(
            {
                "date": day_key,
                "total_kurus": sum(int(p["total_kurus"]) for p in day_purchases),
                "purchase_count": len(day_purchases),
                "item_count": sum(len(p.get("items", [])) for p in day_purchases),
                "can_merge": can_merge,
                "purchases": day_purchases,
            }
        )
    return groups


def _merge_notes(existing_note: str | None, new_note: str | None) -> str | None:
    a = (existing_note or "").strip()
    b = (new_note or "").strip()
    if a and b:
        if b in a:
            return a
        return f"{a} | {b}"[:500]
    return a or b or None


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
        "daily_groups": _build_daily_groups(filtered),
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

    # Pre-parse item prices cleanly before opening transaction
    parsed_prices: dict[str, int | None] = {}
    for item in linked_items:
        raw_price = payload.item_prices.get(item["id"])
        price_kurus: int | None = None
        if raw_price is not None and str(raw_price).strip() != "":
            try:
                price_kurus = parse_tl_to_kurus(raw_price)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=f"{item['name']} fiyatı geçersiz: {exc}") from exc
        parsed_prices[item["id"]] = price_kurus

    now = utc_now_iso()
    purchased_at = _normalize_timestamp(payload.purchased_at)
    day_prefix = purchased_at[:10]
    notes = payload.notes.strip() if payload.notes else None

    # Check if we should auto-merge into an existing same-day purchase
    merge_target: dict | None = None
    if payload.merge_same_day:
        candidates = await db.fetchall(
            """
            SELECT id, title, total_kurus, paid_by, purchased_at, notes
            FROM purchases
            WHERE group_id = ? AND paid_by = ? AND purchased_at LIKE ?
            ORDER BY purchased_at DESC, created_at DESC
            """,
            (session.group_id, paid_by, f"{day_prefix}%"),
        )
        target_part_set = set(unique_participants)
        for cand in candidates:
            part_rows = await db.fetchall(
                "SELECT user_id FROM purchase_participants WHERE purchase_id = ?",
                (cand["id"],),
            )
            if {r["user_id"] for r in part_rows} == target_part_set:
                merge_target = cand
                break

    if merge_target is not None:
        target_id = merge_target["id"]
        new_total_kurus = int(merge_target["total_kurus"]) + total_kurus
        new_shares = split_kurus(new_total_kurus, unique_participants, paid_by)
        merged_notes = _merge_notes(merge_target.get("notes"), notes)
        latest_ts = max(str(merge_target["purchased_at"]), purchased_at)

        tx: list[tuple[str, tuple]] = []

        # Ensure existing standalone purchase has an editable purchase_items row before merging
        existing_items_cnt = await db.fetchone(
            "SELECT COUNT(*) AS cnt FROM purchase_items WHERE purchase_id = ?",
            (target_id,),
        )
        if int((existing_items_cnt or {}).get("cnt") or 0) == 0:
            tx.append(
                (
                    """
                    INSERT INTO purchase_items
                        (id, purchase_id, shopping_item_id, name, quantity, description, price_kurus, purchased_by, purchased_at)
                    VALUES (?, ?, NULL, ?, NULL, NULL, ?, ?, ?)
                    """,
                    (new_id(), target_id, merge_target["title"], int(merge_target["total_kurus"]), paid_by, merge_target["purchased_at"]),
                )
            )

        tx.extend(
            [
                (
                    """
                    UPDATE purchases
                    SET total_kurus = ?, purchased_at = ?, notes = ?
                    WHERE id = ? AND group_id = ?
                    """,
                    (new_total_kurus, latest_ts, merged_notes, target_id, session.group_id),
                ),
                (
                    """
                    UPDATE expenses
                    SET amount_kurus = ?, expense_date = ?
                    WHERE purchase_id = ? AND group_id = ?
                    """,
                    (new_total_kurus, latest_ts, target_id, session.group_id),
                ),
                ("DELETE FROM purchase_participants WHERE purchase_id = ?", (target_id,)),
            ]
        )

        for uid, share_kurus in new_shares:
            tx.append(
                (
                    "INSERT INTO purchase_participants (id, purchase_id, user_id, share_kurus) VALUES (?, ?, ?, ?)",
                    (new_id(), target_id, uid, share_kurus),
                )
            )

        if linked_items:
            for item in linked_items:
                tx.append(
                    (
                        """
                        INSERT INTO purchase_items
                            (id, purchase_id, shopping_item_id, name, quantity, description, price_kurus, purchased_by, purchased_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            new_id(),
                            target_id,
                            item["id"],
                            item["name"],
                            item["quantity"],
                            item["description"],
                            parsed_prices[item["id"]],
                            paid_by,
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
                        (target_id, paid_by, purchased_at, now, item["id"], session.group_id),
                    )
                )
        else:
            tx.append(
                (
                    """
                    INSERT INTO purchase_items
                        (id, purchase_id, shopping_item_id, name, quantity, description, price_kurus, purchased_by, purchased_at)
                    VALUES (?, ?, NULL, ?, NULL, ?, ?, ?, ?)
                    """,
                    (new_id(), target_id, title, notes, total_kurus, paid_by, purchased_at),
                )
            )

        await db.execute_tx(tx)
        broker.publish(session.group_id, "purchases_updated", {"action": "merged", "purchase_id": target_id})
        broker.publish(session.group_id, "balances_updated", {"purchase_id": target_id})
        if linked_items:
            broker.publish(session.group_id, "shopping_updated", {"action": "completed", "purchase_id": target_id})

        return {
            "id": target_id,
            "merged": True,
            "title": merge_target["title"],
            "total_kurus": new_total_kurus,
            "paid_by": paid_by,
            "purchased_at": latest_ts,
            "shares": [{"user_id": u, "share_kurus": s} for u, s in new_shares],
            "linked_item_count": len(linked_items),
        }

    # Create a brand new purchase record
    shares = split_kurus(total_kurus, unique_participants, paid_by)
    purchase_id = new_id()

    tx = [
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
                    parsed_prices[item["id"]],
                    paid_by,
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
        "merged": False,
        "title": title,
        "total_kurus": total_kurus,
        "paid_by": paid_by,
        "purchased_at": purchased_at,
        "shares": [{"user_id": u, "share_kurus": s} for u, s in shares],
        "linked_item_count": len(linked_items),
    }


@router.post("/merge-day")
async def merge_day_purchases(
    payload: MergeDayRequest,
    request: Request,
    session: SessionContext = Depends(get_current_session),
):
    db: Database = request.app.state.db
    day_str = payload.date.strip()
    try:
        datetime.strptime(day_str, "%Y-%m-%d")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Geçersiz tarih formatı (YYYY-AA-GG).") from exc

    day_purchases = await db.fetchall(
        """
        SELECT id, title, total_kurus, paid_by, purchased_at, notes
        FROM purchases
        WHERE group_id = ? AND purchased_at LIKE ?
        ORDER BY purchased_at ASC, created_at ASC
        """,
        (session.group_id, f"{day_str}%"),
    )
    if len(day_purchases) < 2:
        return {"merged_groups": 0, "merged_purchases": 0}

    buckets: dict[tuple[str, tuple[str, ...]], list[dict]] = defaultdict(list)
    for p in day_purchases:
        part_rows = await db.fetchall(
            "SELECT user_id FROM purchase_participants WHERE purchase_id = ?",
            (p["id"],),
        )
        part_key = tuple(sorted(r["user_id"] for r in part_rows))
        buckets[(p["paid_by"], part_key)].append(p)

    merged_groups = 0
    merged_purchases = 0
    tx: list[tuple[str, tuple]] = []

    for (paid_by, part_key), plist in buckets.items():
        if len(plist) < 2 or not part_key:
            continue
        merged_groups += 1
        primary = plist[0]
        primary_id = primary["id"]
        secondaries = plist[1:]
        total_kurus = sum(int(p["total_kurus"]) for p in plist)
        latest_ts = max(str(p["purchased_at"]) for p in plist)
        combined_notes: str | None = primary.get("notes")
        for sec in secondaries:
            combined_notes = _merge_notes(combined_notes, sec.get("notes"))

        # Ensure every purchase without purchase_items keeps an editable line item
        for p in plist:
            cnt_row = await db.fetchone(
                "SELECT COUNT(*) AS cnt FROM purchase_items WHERE purchase_id = ?",
                (p["id"],),
            )
            if int((cnt_row or {}).get("cnt") or 0) == 0:
                tx.append(
                    (
                        """
                        INSERT INTO purchase_items
                            (id, purchase_id, shopping_item_id, name, quantity, description, price_kurus, purchased_by, purchased_at)
                        VALUES (?, ?, NULL, ?, NULL, NULL, ?, ?, ?)
                        """,
                        (new_id(), primary_id, p["title"], int(p["total_kurus"]), paid_by, p["purchased_at"]),
                    )
                )

        for sec in secondaries:
            sec_id = sec["id"]
            merged_purchases += 1
            tx.append(("UPDATE purchase_items SET purchase_id = ? WHERE purchase_id = ?", (primary_id, sec_id)))
            tx.append(("UPDATE shopping_items SET purchase_id = ? WHERE purchase_id = ? AND group_id = ?", (primary_id, sec_id, session.group_id)))
            tx.append(("DELETE FROM purchase_participants WHERE purchase_id = ?", (sec_id,)))
            tx.append(("DELETE FROM expenses WHERE purchase_id = ? AND group_id = ?", (sec_id, session.group_id)))
            tx.append(("DELETE FROM purchases WHERE id = ? AND group_id = ?", (sec_id, session.group_id)))

        new_shares = split_kurus(total_kurus, list(part_key), paid_by)
        tx.append(
            (
                "UPDATE purchases SET total_kurus = ?, purchased_at = ?, notes = ? WHERE id = ? AND group_id = ?",
                (total_kurus, latest_ts, combined_notes, primary_id, session.group_id),
            )
        )
        tx.append(
            (
                "UPDATE expenses SET amount_kurus = ?, expense_date = ? WHERE purchase_id = ? AND group_id = ?",
                (total_kurus, latest_ts, primary_id, session.group_id),
            )
        )
        tx.append(("DELETE FROM purchase_participants WHERE purchase_id = ?", (primary_id,)))
        for uid, share_kurus in new_shares:
            tx.append(
                (
                    "INSERT INTO purchase_participants (id, purchase_id, user_id, share_kurus) VALUES (?, ?, ?, ?)",
                    (new_id(), primary_id, uid, share_kurus),
                )
            )

    if tx:
        await db.execute_tx(tx)
        broker.publish(session.group_id, "purchases_updated", {"action": "merged_day", "date": day_str})
        broker.publish(session.group_id, "balances_updated", {"date": day_str})

    return {"merged_groups": merged_groups, "merged_purchases": merged_purchases}


@router.patch("/{purchase_id}")
async def update_purchase(
    purchase_id: str,
    payload: PurchaseUpdate,
    request: Request,
    session: SessionContext = Depends(get_current_session),
):
    db: Database = request.app.state.db
    existing = await db.fetchone(
        "SELECT * FROM purchases WHERE id = ? AND group_id = ? LIMIT 1",
        (purchase_id, session.group_id),
    )
    if not existing:
        raise HTTPException(status_code=404, detail="Alışveriş kaydı bulunamadı.")

    new_title = payload.title.strip() if payload.title is not None else existing["title"]
    if not new_title:
        raise HTTPException(status_code=400, detail="Alışveriş başlığı boş olamaz.")

    if payload.total_tl is not None:
        try:
            new_total_kurus = parse_tl_to_kurus(payload.total_tl)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if new_total_kurus <= 0:
            raise HTTPException(status_code=400, detail="Toplam tutar 0'dan büyük olmalıdır.")
    else:
        new_total_kurus = int(existing["total_kurus"])

    group_members = await db.fetchall(
        "SELECT user_id FROM group_members WHERE group_id = ?",
        (session.group_id,),
    )
    valid_user_ids = {r["user_id"] for r in group_members}

    new_paid_by = payload.paid_by.strip() if payload.paid_by else existing["paid_by"]
    if new_paid_by not in valid_user_ids:
        raise HTTPException(status_code=400, detail="Ödemeyi yapan kişi bu gruba ait değil.")

    if payload.participant_ids is not None:
        new_participants = list(dict.fromkeys(uid.strip() for uid in payload.participant_ids if uid.strip()))
        if not new_participants:
            raise HTTPException(status_code=400, detail="En az bir katılımcı seçilmelidir.")
        for uid in new_participants:
            if uid not in valid_user_ids:
                raise HTTPException(status_code=400, detail="Seçilen katılımcılardan biri bu gruba ait değil.")
    else:
        part_rows = await db.fetchall(
            "SELECT user_id FROM purchase_participants WHERE purchase_id = ?",
            (purchase_id,),
        )
        new_participants = [r["user_id"] for r in part_rows] or [new_paid_by]

    new_purchased_at = _normalize_timestamp(payload.purchased_at) if payload.purchased_at else existing["purchased_at"]
    new_notes = (payload.notes.strip() or None) if payload.notes is not None else existing["notes"]
    new_shares = split_kurus(new_total_kurus, new_participants, new_paid_by)

    tx: list[tuple[str, tuple]] = [
        (
            """
            UPDATE purchases
            SET title = ?, total_kurus = ?, paid_by = ?, purchased_at = ?, notes = ?
            WHERE id = ? AND group_id = ?
            """,
            (new_title, new_total_kurus, new_paid_by, new_purchased_at, new_notes, purchase_id, session.group_id),
        ),
        (
            """
            UPDATE expenses
            SET title = ?, amount_kurus = ?, paid_by = ?, expense_date = ?
            WHERE purchase_id = ? AND group_id = ?
            """,
            (new_title, new_total_kurus, new_paid_by, new_purchased_at, purchase_id, session.group_id),
        ),
        ("DELETE FROM purchase_participants WHERE purchase_id = ?", (purchase_id,)),
    ]
    for uid, share_kurus in new_shares:
        tx.append(
            (
                "INSERT INTO purchase_participants (id, purchase_id, user_id, share_kurus) VALUES (?, ?, ?, ?)",
                (new_id(), purchase_id, uid, share_kurus),
            )
        )

    await db.execute_tx(tx)
    broker.publish(session.group_id, "purchases_updated", {"action": "updated", "purchase_id": purchase_id})
    broker.publish(session.group_id, "balances_updated", {"purchase_id": purchase_id})

    return {
        "id": purchase_id,
        "title": new_title,
        "total_kurus": new_total_kurus,
        "paid_by": new_paid_by,
        "purchased_at": new_purchased_at,
        "notes": new_notes,
        "shares": [{"user_id": u, "share_kurus": s} for u, s in new_shares],
    }


@router.patch("/{purchase_id}/items/{item_id}")
async def update_purchase_item(
    purchase_id: str,
    item_id: str,
    payload: PurchaseItemUpdate,
    request: Request,
    session: SessionContext = Depends(get_current_session),
):
    db: Database = request.app.state.db
    purchase = await db.fetchone(
        "SELECT * FROM purchases WHERE id = ? AND group_id = ? LIMIT 1",
        (purchase_id, session.group_id),
    )
    if not purchase:
        raise HTTPException(status_code=404, detail="Alışveriş kaydı bulunamadı.")

    item = await db.fetchone(
        "SELECT * FROM purchase_items WHERE id = ? AND purchase_id = ? LIMIT 1",
        (item_id, purchase_id),
    )
    if not item:
        raise HTTPException(status_code=404, detail="Ürün bu alışveriş kaydında bulunamadı.")

    new_name = payload.name.strip() if payload.name is not None else item["name"]
    if not new_name:
        raise HTTPException(status_code=400, detail="Ürün adı boş olamaz.")

    new_qty = (payload.quantity.strip() or None) if payload.quantity is not None else item["quantity"]
    new_desc = (payload.description.strip() or None) if payload.description is not None else item["description"]

    old_price_kurus = int(item["price_kurus"]) if item["price_kurus"] is not None else None
    price_provided = "price_tl" in payload.model_fields_set
    if price_provided:
        if payload.price_tl is None or str(payload.price_tl).strip() == "":
            new_price_kurus = None
        else:
            try:
                new_price_kurus = parse_tl_to_kurus(payload.price_tl)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=f"Geçersiz fiyat: {exc}") from exc
    else:
        new_price_kurus = old_price_kurus

    tx: list[tuple[str, tuple]] = [
        (
            """
            UPDATE purchase_items
            SET name = ?, quantity = ?, description = ?, price_kurus = ?
            WHERE id = ? AND purchase_id = ?
            """,
            (new_name, new_qty, new_desc, new_price_kurus, item_id, purchase_id),
        )
    ]

    if item.get("shopping_item_id"):
        tx.append(
            (
                """
                UPDATE shopping_items
                SET name = ?, quantity = ?, description = ?, updated_at = ?
                WHERE id = ? AND group_id = ?
                """,
                (new_name, new_qty, new_desc, utc_now_iso(), item["shopping_item_id"], session.group_id),
            )
        )

    new_total_kurus = int(purchase["total_kurus"])
    if price_provided and payload.adjust_purchase_total:
        delta = (new_price_kurus or 0) - (old_price_kurus or 0)
        if delta != 0 and new_total_kurus + delta > 0:
            new_total_kurus += delta
            part_rows = await db.fetchall(
                "SELECT user_id FROM purchase_participants WHERE purchase_id = ?",
                (purchase_id,),
            )
            part_ids = [r["user_id"] for r in part_rows] or [purchase["paid_by"]]
            new_shares = split_kurus(new_total_kurus, part_ids, purchase["paid_by"])
            tx.append(
                (
                    "UPDATE purchases SET total_kurus = ? WHERE id = ? AND group_id = ?",
                    (new_total_kurus, purchase_id, session.group_id),
                )
            )
            tx.append(
                (
                    "UPDATE expenses SET amount_kurus = ? WHERE purchase_id = ? AND group_id = ?",
                    (new_total_kurus, purchase_id, session.group_id),
                )
            )
            tx.append(("DELETE FROM purchase_participants WHERE purchase_id = ?", (purchase_id,)))
            for uid, share_kurus in new_shares:
                tx.append(
                    (
                        "INSERT INTO purchase_participants (id, purchase_id, user_id, share_kurus) VALUES (?, ?, ?, ?)",
                        (new_id(), purchase_id, uid, share_kurus),
                    )
                )

    await db.execute_tx(tx)
    broker.publish(session.group_id, "purchases_updated", {"action": "item_updated", "purchase_id": purchase_id})
    broker.publish(session.group_id, "balances_updated", {"purchase_id": purchase_id})

    return {
        "id": item_id,
        "purchase_id": purchase_id,
        "name": new_name,
        "quantity": new_qty,
        "description": new_desc,
        "price_kurus": new_price_kurus,
        "purchase_total_kurus": new_total_kurus,
    }


@router.delete("/{purchase_id}/items/{item_id}")
async def delete_purchase_item(
    purchase_id: str,
    item_id: str,
    request: Request,
    adjust_total: bool = Query(default=True),
    session: SessionContext = Depends(get_current_session),
):
    db: Database = request.app.state.db
    purchase = await db.fetchone(
        "SELECT * FROM purchases WHERE id = ? AND group_id = ? LIMIT 1",
        (purchase_id, session.group_id),
    )
    if not purchase:
        raise HTTPException(status_code=404, detail="Alışveriş kaydı bulunamadı.")

    item = await db.fetchone(
        "SELECT * FROM purchase_items WHERE id = ? AND purchase_id = ? LIMIT 1",
        (item_id, purchase_id),
    )
    if not item:
        raise HTTPException(status_code=404, detail="Ürün bu alışveriş kaydında bulunamadı.")

    tx: list[tuple[str, tuple]] = [
        ("DELETE FROM purchase_items WHERE id = ? AND purchase_id = ?", (item_id, purchase_id)),
    ]
    if item.get("shopping_item_id"):
        tx.append(
            (
                "DELETE FROM shopping_items WHERE id = ? AND group_id = ?",
                (item["shopping_item_id"], session.group_id),
            )
        )

    new_total_kurus = int(purchase["total_kurus"])
    item_price = int(item["price_kurus"]) if item["price_kurus"] is not None else 0
    if adjust_total and item_price > 0 and new_total_kurus - item_price > 0:
        new_total_kurus -= item_price
        part_rows = await db.fetchall(
            "SELECT user_id FROM purchase_participants WHERE purchase_id = ?",
            (purchase_id,),
        )
        part_ids = [r["user_id"] for r in part_rows] or [purchase["paid_by"]]
        new_shares = split_kurus(new_total_kurus, part_ids, purchase["paid_by"])
        tx.append(
            (
                "UPDATE purchases SET total_kurus = ? WHERE id = ? AND group_id = ?",
                (new_total_kurus, purchase_id, session.group_id),
            )
        )
        tx.append(
            (
                "UPDATE expenses SET amount_kurus = ? WHERE purchase_id = ? AND group_id = ?",
                (new_total_kurus, purchase_id, session.group_id),
            )
        )
        tx.append(("DELETE FROM purchase_participants WHERE purchase_id = ?", (purchase_id,)))
        for uid, share_kurus in new_shares:
            tx.append(
                (
                    "INSERT INTO purchase_participants (id, purchase_id, user_id, share_kurus) VALUES (?, ?, ?, ?)",
                    (new_id(), purchase_id, uid, share_kurus),
                )
            )

    await db.execute_tx(tx)
    broker.publish(session.group_id, "purchases_updated", {"action": "item_deleted", "purchase_id": purchase_id})
    broker.publish(session.group_id, "balances_updated", {"purchase_id": purchase_id})
    return {"ok": True, "purchase_total_kurus": new_total_kurus}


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
