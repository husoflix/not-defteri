from __future__ import annotations

from typing import Any

from app.db import Database
from app.finance import compute_group_balances

ALLOWED_AVATAR_COLORS = {
    "#48A6B8",
    "#75C5D0",
    "#52B788",
    "#5B9BD5",
    "#4CA89E",
    "#6B8CAE",
    "#3E92A3",
    "#7DA3B8",
}

DEFAULT_AVATAR_PALETTE = [
    "#48A6B8",
    "#52B788",
    "#5B9BD5",
    "#4CA89E",
    "#6B8CAE",
    "#75C5D0",
]


def sanitize_avatar_color(color: str | None, fallback_index: int = 0) -> str:
    if color and color.strip().upper() in {c.upper() for c in ALLOWED_AVATAR_COLORS}:
        return color.strip()
    return DEFAULT_AVATAR_PALETTE[fallback_index % len(DEFAULT_AVATAR_PALETTE)]


async def load_group_members(db: Database, group_id: str, include_inactive: bool = True) -> list[dict[str, Any]]:
    sql = """
        SELECT
            u.id,
            u.name,
            u.avatar_color,
            CASE WHEN u.pin_hash IS NOT NULL AND u.pin_hash != '' THEN 1 ELSE 0 END AS has_pin,
            gm.role,
            gm.is_active,
            gm.joined_at
        FROM group_members gm
        JOIN users u ON u.id = gm.user_id
        WHERE gm.group_id = ?
    """
    if not include_inactive:
        sql += " AND gm.is_active = 1"
    sql += " ORDER BY gm.is_active DESC, gm.joined_at ASC, gm.rowid ASC"
    return await db.fetchall(sql, (group_id,))


async def load_group_finance_data(db: Database, group_id: str) -> dict[str, Any]:
    members = await load_group_members(db, group_id, include_inactive=True)
    purchases = await db.fetchall(
        """
        SELECT id, group_id, title, total_kurus, paid_by, purchased_at, created_by, notes, created_at
        FROM purchases
        WHERE group_id = ?
        ORDER BY purchased_at DESC, created_at DESC
        """,
        (group_id,),
    )
    participants = await db.fetchall(
        """
        SELECT pp.id, pp.purchase_id, pp.user_id, pp.share_kurus
        FROM purchase_participants pp
        JOIN purchases p ON p.id = pp.purchase_id
        WHERE p.group_id = ?
        """,
        (group_id,),
    )
    items = await db.fetchall(
        """
        SELECT pi.id, pi.purchase_id, pi.shopping_item_id, pi.name, pi.quantity, pi.description,
               pi.price_kurus, pi.purchased_by, pi.purchased_at
        FROM purchase_items pi
        JOIN purchases p ON p.id = pi.purchase_id
        WHERE p.group_id = ?
        ORDER BY pi.purchased_at ASC, pi.name ASC
        """,
        (group_id,),
    )
    payments = await db.fetchall(
        """
        SELECT id, group_id, from_user_id, to_user_id, amount_kurus, note, paid_at, created_by, created_at
        FROM payments
        WHERE group_id = ?
        ORDER BY paid_at DESC, created_at DESC
        """,
        (group_id,),
    )

    balances = compute_group_balances(members, purchases, participants, payments)
    return {
        "members": members,
        "purchases": purchases,
        "participants": participants,
        "items": items,
        "payments": payments,
        "balances": balances,
    }


def enrich_purchases(
    purchases: list[dict[str, Any]],
    participants: list[dict[str, Any]],
    items: list[dict[str, Any]],
    member_map: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    parts_by_purchase: dict[str, list[dict[str, Any]]] = {}
    for pp in participants:
        uid = pp["user_id"]
        m = member_map.get(uid, {"id": uid, "name": "Bilinmeyen", "avatar_color": "#48A6B8"})
        parts_by_purchase.setdefault(pp["purchase_id"], []).append(
            {
                "user_id": uid,
                "name": m["name"],
                "avatar_color": m["avatar_color"],
                "share_kurus": int(pp["share_kurus"]),
            }
        )

    items_by_purchase: dict[str, list[dict[str, Any]]] = {}
    for it in items:
        buyer_id = it["purchased_by"]
        bm = member_map.get(buyer_id, {"id": buyer_id, "name": "Bilinmeyen", "avatar_color": "#48A6B8"})
        items_by_purchase.setdefault(it["purchase_id"], []).append(
            {
                "id": it["id"],
                "shopping_item_id": it["shopping_item_id"],
                "name": it["name"],
                "quantity": it["quantity"],
                "description": it["description"],
                "price_kurus": int(it["price_kurus"]) if it["price_kurus"] is not None else None,
                "purchased_by": buyer_id,
                "purchased_by_name": bm["name"],
                "purchased_by_color": bm["avatar_color"],
                "purchased_at": it["purchased_at"],
            }
        )

    enriched: list[dict[str, Any]] = []
    for p in purchases:
        pid = p["id"]
        payer = member_map.get(p["paid_by"], {"id": p["paid_by"], "name": "Bilinmeyen", "avatar_color": "#48A6B8"})
        p_parts = sorted(
            parts_by_purchase.get(pid, []),
            key=lambda x: (0 if x["user_id"] == p["paid_by"] else 1, x["name"]),
        )
        p_items = items_by_purchase.get(pid, [])
        participant_count = len(p_parts) or 1
        enriched.append(
            {
                "id": pid,
                "title": p["title"],
                "total_kurus": int(p["total_kurus"]),
                "paid_by": p["paid_by"],
                "payer_name": payer["name"],
                "payer_avatar_color": payer["avatar_color"],
                "purchased_at": p["purchased_at"],
                "notes": p["notes"],
                "created_at": p["created_at"],
                "participant_count": len(p_parts),
                "per_person_approx_kurus": int(p["total_kurus"]) // participant_count,
                "participants": p_parts,
                "items": p_items,
            }
        )
    return enriched
