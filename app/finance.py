from __future__ import annotations

from collections import defaultdict
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any


def parse_tl_to_kurus(value: str | int | float | Decimal) -> int:
    """Parse a Turkish Lira amount into exact integer kuruş.

    Accepts strings like "900", "900,50", "900.50", "1.250,75", "1,250.75".
    Rejects negative or malformed values.
    """
    if isinstance(value, bool):
        raise ValueError("Geçersiz tutar.")
    if isinstance(value, Decimal):
        dec = value
    elif isinstance(value, int):
        dec = Decimal(value)
    elif isinstance(value, float):
        dec = Decimal(str(value))
    elif isinstance(value, str):
        raw = value.strip().replace("₺", "").replace("TL", "").replace("tl", "").strip()
        raw = raw.replace(" ", "")
        if not raw:
            raise ValueError("Tutar boş olamaz.")
        if "," in raw and "." in raw:
            # Determine decimal separator by whichever appears last
            if raw.rfind(",") > raw.rfind("."):
                raw = raw.replace(".", "").replace(",", ".")
            else:
                raw = raw.replace(",", "")
        elif "," in raw:
            # If exactly one comma followed by 1-2 digits, treat as decimal comma
            if raw.count(",") == 1 and len(raw.split(",")[1]) <= 2:
                raw = raw.replace(",", ".")
            else:
                raw = raw.replace(",", "")
        try:
            dec = Decimal(raw)
        except InvalidOperation as exc:
            raise ValueError(f"Geçersiz tutar: {value}") from exc
    else:
        raise ValueError("Geçersiz tutar.")

    if not dec.is_finite() or dec < 0:
        raise ValueError("Tutar negatif olamaz.")

    kurus = int((dec * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return kurus


def format_kurus(kurus: int) -> str:
    sign = "-" if kurus < 0 else ""
    abs_k = abs(int(kurus))
    tl, rem = divmod(abs_k, 100)
    tl_str = f"{tl:,}".replace(",", ".")
    if rem == 0:
        return f"{sign}{tl_str} TL"
    return f"{sign}{tl_str},{rem:02d} TL"


def split_kurus(
    total_kurus: int,
    participant_ids: list[str],
    paid_by: str,
) -> list[tuple[str, int]]:
    """Split integer kuruş exactly across participants with remainder safety.

    If `paid_by` is among participants, `paid_by` is ordered first so they absorb
    any 1-kuruş rounding remainder cleanly. Sum of returned shares always equals `total_kurus`.
    """
    if total_kurus < 0:
        raise ValueError("Toplam tutar negatif olamaz.")
    unique_ids = list(dict.fromkeys(uid for uid in participant_ids if uid))
    if not unique_ids:
        raise ValueError("En az bir katılımcı seçilmelidir.")

    others = sorted(uid for uid in unique_ids if uid != paid_by)
    ordered = ([paid_by] + others) if paid_by in unique_ids else sorted(unique_ids)

    base, rem = divmod(int(total_kurus), len(ordered))
    shares: list[tuple[str, int]] = []
    for idx, uid in enumerate(ordered):
        share = base + (1 if idx < rem else 0)
        shares.append((uid, share))

    assert sum(s for _, s in shares) == int(total_kurus)
    return shares


def compute_group_balances(
    members: list[dict[str, Any]],
    purchases: list[dict[str, Any]],
    participants: list[dict[str, Any]],
    payments: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute exact integer-kuruş pairwise debts and per-member financial summaries."""
    member_map: dict[str, dict[str, Any]] = {}
    for m in members:
        uid = m["id"]
        member_map[uid] = {
            "id": uid,
            "name": m["name"],
            "avatar_color": m["avatar_color"],
            "role": m.get("role", "member"),
            "is_active": int(m.get("is_active", 1)),
            "has_pin": bool(m.get("has_pin", False)),
            "total_spent_kurus": 0,
            "total_share_kurus": 0,
            "total_debt_incurred_kurus": 0,
            "total_payments_made_kurus": 0,
            "total_payments_received_kurus": 0,
            "remaining_debt_kurus": 0,
            "remaining_receivable_kurus": 0,
            "net_balance_kurus": 0,
        }

    purchase_by_id: dict[str, dict[str, Any]] = {}
    for p in purchases:
        purchase_by_id[p["id"]] = p
        payer = p["paid_by"]
        if payer in member_map:
            member_map[payer]["total_spent_kurus"] += int(p["total_kurus"])

    # raw_owed[(debtor, creditor)] = total kuruş debtor owes creditor
    raw_owed: dict[tuple[str, str], int] = defaultdict(int)
    user_ids: set[str] = set(member_map.keys())

    for part in participants:
        p = purchase_by_id.get(part["purchase_id"])
        if not p:
            continue
        uid = part["user_id"]
        payer = p["paid_by"]
        share = int(part["share_kurus"])
        user_ids.add(uid)
        user_ids.add(payer)

        if uid in member_map:
            member_map[uid]["total_share_kurus"] += share
        if uid != payer:
            raw_owed[(uid, payer)] += share
            if uid in member_map:
                member_map[uid]["total_debt_incurred_kurus"] += share

    for pay in payments:
        from_id = pay["from_user_id"]
        to_id = pay["to_user_id"]
        amount = int(pay["amount_kurus"])
        user_ids.add(from_id)
        user_ids.add(to_id)
        raw_owed[(from_id, to_id)] -= amount
        if from_id in member_map:
            member_map[from_id]["total_payments_made_kurus"] += amount
        if to_id in member_map:
            member_map[to_id]["total_payments_received_kurus"] += amount

    pairwise_debts: list[dict[str, Any]] = []
    sorted_ids = sorted(user_ids)
    for i in range(len(sorted_ids)):
        for j in range(i + 1, len(sorted_ids)):
            a, b = sorted_ids[i], sorted_ids[j]
            net = raw_owed.get((a, b), 0) - raw_owed.get((b, a), 0)
            if net > 0:
                debtor_id, creditor_id, amount = a, b, net
            elif net < 0:
                debtor_id, creditor_id, amount = b, a, -net
            else:
                continue

            if debtor_id in member_map:
                member_map[debtor_id]["remaining_debt_kurus"] += amount
            if creditor_id in member_map:
                member_map[creditor_id]["remaining_receivable_kurus"] += amount

            debtor = member_map.get(debtor_id, {"id": debtor_id, "name": "Bilinmeyen", "avatar_color": "#48A6B8"})
            creditor = member_map.get(creditor_id, {"id": creditor_id, "name": "Bilinmeyen", "avatar_color": "#48A6B8"})
            pairwise_debts.append(
                {
                    "from_user_id": debtor_id,
                    "from_user_name": debtor["name"],
                    "from_avatar_color": debtor["avatar_color"],
                    "to_user_id": creditor_id,
                    "to_user_name": creditor["name"],
                    "to_avatar_color": creditor["avatar_color"],
                    "amount_kurus": amount,
                }
            )

    pairwise_debts.sort(key=lambda d: (-d["amount_kurus"], d["from_user_name"], d["to_user_name"]))

    for summary in member_map.values():
        summary["net_balance_kurus"] = (
            summary["remaining_receivable_kurus"] - summary["remaining_debt_kurus"]
        )

    total_unpaid_debt_kurus = sum(d["amount_kurus"] for d in pairwise_debts)

    return {
        "member_summaries": list(member_map.values()),
        "member_map": member_map,
        "pairwise_debts": pairwise_debts,
        "total_unpaid_debt_kurus": total_unpaid_debt_kurus,
    }


def compute_monthly_summary(
    year: int | None,
    month: int | None,
    members: list[dict[str, Any]],
    purchases: list[dict[str, Any]],
    participants: list[dict[str, Any]],
    items: list[dict[str, Any]],
    overall_balances: dict[str, Any],
) -> dict[str, Any]:
    """Compute monthly spending stats and per-member breakdown."""
    prefix: str | None = None
    if year and month:
        prefix = f"{year:04d}-{month:02d}"
    elif year:
        prefix = f"{year:04d}-"

    if prefix:
        filtered_purchases = [p for p in purchases if str(p.get("purchased_at", "")).startswith(prefix)]
    else:
        filtered_purchases = list(purchases)

    filtered_ids = {p["id"] for p in filtered_purchases}
    filtered_participants = [pp for pp in participants if pp["purchase_id"] in filtered_ids]
    filtered_items = [it for it in items if it["purchase_id"] in filtered_ids]

    total_spent_kurus = sum(int(p["total_kurus"]) for p in filtered_purchases)
    active_members = [m for m in members if int(m.get("is_active", 1)) == 1]
    divisor = len(active_members) if active_members else max(len(members), 1)
    per_person_avg_kurus = total_spent_kurus // divisor if divisor > 0 else 0

    month_paid: dict[str, int] = defaultdict(int)
    month_share: dict[str, int] = defaultdict(int)

    for p in filtered_purchases:
        month_paid[p["paid_by"]] += int(p["total_kurus"])
    for pp in filtered_participants:
        month_share[pp["user_id"]] += int(pp["share_kurus"])

    overall_map = overall_balances["member_map"]
    member_breakdown: list[dict[str, Any]] = []
    for m in members:
        uid = m["id"]
        ov = overall_map.get(uid, {})
        paid = month_paid.get(uid, 0)
        share = month_share.get(uid, 0)
        if int(m.get("is_active", 1)) != 1 and paid == 0 and share == 0:
            continue
        member_breakdown.append(
            {
                "id": uid,
                "name": m["name"],
                "avatar_color": m["avatar_color"],
                "paid_kurus": paid,
                "share_kurus": share,
                "net_month_kurus": paid - share,
                "remaining_debt_kurus": ov.get("remaining_debt_kurus", 0),
                "remaining_receivable_kurus": ov.get("remaining_receivable_kurus", 0),
            }
        )

    return {
        "year": year,
        "month": month,
        "total_spent_kurus": total_spent_kurus,
        "purchase_count": len(filtered_purchases),
        "item_count": len(filtered_items),
        "per_person_avg_kurus": per_person_avg_kurus,
        "member_breakdown": member_breakdown,
    }
