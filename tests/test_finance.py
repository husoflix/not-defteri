from __future__ import annotations

import pytest

from app.finance import (
    compute_group_balances,
    format_kurus,
    parse_tl_to_kurus,
    split_kurus,
)


def test_parse_tl_to_kurus_variants():
    assert parse_tl_to_kurus("900") == 90000
    assert parse_tl_to_kurus("900,50") == 90050
    assert parse_tl_to_kurus("900.50") == 90050
    assert parse_tl_to_kurus("1.250,75") == 125075
    assert parse_tl_to_kurus("1,250.75") == 125075
    assert parse_tl_to_kurus("33,33 TL") == 3333
    assert parse_tl_to_kurus(900) == 90000
    assert parse_tl_to_kurus(12.34) == 1234

    with pytest.raises(ValueError):
        parse_tl_to_kurus("-10")
    with pytest.raises(ValueError):
        parse_tl_to_kurus("abc")


def test_format_kurus():
    assert format_kurus(90000) == "900 TL"
    assert format_kurus(3334) == "33,34 TL"
    assert format_kurus(125075) == "1.250,75 TL"
    assert format_kurus(-20000) == "-200 TL"


def test_split_kurus_exact_and_remainder():
    # 900 TL / 3 = 300, 300, 300
    shares_900 = split_kurus(90000, ["u1", "u2", "u3"], paid_by="u1")
    assert dict(shares_900) == {"u1": 30000, "u2": 30000, "u3": 30000}
    assert sum(s for _, s in shares_900) == 90000

    # 100 TL / 3 = 33.34 (payer u2), 33.33, 33.33
    shares_100 = split_kurus(10000, ["u1", "u2", "u3"], paid_by="u2")
    share_map = dict(shares_100)
    assert share_map["u2"] == 3334
    assert share_map["u1"] == 3333
    assert share_map["u3"] == 3333
    assert sum(share_map.values()) == 10000

    # 4 and 5 people
    shares_4 = split_kurus(10001, ["u1", "u2", "u3", "u4"], paid_by="u1")
    assert sum(s for _, s in shares_4) == 10001
    assert dict(shares_4)["u1"] == 2501

    shares_5 = split_kurus(10003, ["u1", "u2", "u3", "u4", "u5"], paid_by="u3")
    assert sum(s for _, s in shares_5) == 10003
    assert sorted(s for _, s in shares_5) == [2000, 2000, 2001, 2001, 2001]


def test_pairwise_balances_and_partial_payment():
    members = [
        {"id": "h", "name": "Hüseyin", "avatar_color": "#48A6B8", "is_active": 1},
        {"id": "d", "name": "Dalton", "avatar_color": "#52B788", "is_active": 1},
        {"id": "a", "name": "Ata", "avatar_color": "#5B9BD5", "is_active": 1},
    ]
    purchases = [
        {"id": "p1", "total_kurus": 90000, "paid_by": "h", "purchased_at": "2026-12-27T10:00:00Z"},
    ]
    participants = [
        {"purchase_id": "p1", "user_id": "h", "share_kurus": 30000},
        {"purchase_id": "p1", "user_id": "d", "share_kurus": 30000},
        {"purchase_id": "p1", "user_id": "a", "share_kurus": 30000},
    ]
    # Initially Dalton owes 300, Ata owes 300
    res = compute_group_balances(members, purchases, participants, [])
    assert res["total_unpaid_debt_kurus"] == 60000
    assert res["member_map"]["h"]["remaining_receivable_kurus"] == 60000
    assert res["member_map"]["d"]["remaining_debt_kurus"] == 30000
    assert res["member_map"]["a"]["remaining_debt_kurus"] == 30000

    # Partial payment: Dalton pays 100 TL to Hüseyin -> owes 200 TL
    payments = [
        {"id": "pay1", "from_user_id": "d", "to_user_id": "h", "amount_kurus": 10000},
    ]
    res2 = compute_group_balances(members, purchases, participants, payments)
    assert res2["total_unpaid_debt_kurus"] == 50000
    assert res2["member_map"]["d"]["remaining_debt_kurus"] == 20000
    assert res2["member_map"]["d"]["total_payments_made_kurus"] == 10000
    assert res2["member_map"]["h"]["remaining_receivable_kurus"] == 50000

    # Mutual netting: Ata pays 450 TL for all 3 (150 each) -> Ata owed 150 by H and 150 by D
    # So A vs H nets from A owes 300 to A owes 150
    purchases2 = purchases + [
        {"id": "p2", "total_kurus": 45000, "paid_by": "a", "purchased_at": "2026-12-27T12:00:00Z"},
    ]
    participants2 = participants + [
        {"purchase_id": "p2", "user_id": "h", "share_kurus": 15000},
        {"purchase_id": "p2", "user_id": "d", "share_kurus": 15000},
        {"purchase_id": "p2", "user_id": "a", "share_kurus": 15000},
    ]
    res3 = compute_group_balances(members, purchases2, participants2, payments)
    assert res3["member_map"]["h"]["net_balance_kurus"] == 35000  # 500 - 150
    assert res3["member_map"]["d"]["net_balance_kurus"] == -35000  # -200 - 150
    assert res3["member_map"]["a"]["net_balance_kurus"] == 0  # +150 - 150
