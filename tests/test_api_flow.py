from __future__ import annotations

from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient

from app.archive import sweep_expired_shopping_items
from app.db import LocalSQLiteDatabase
from app.main import create_app


def _make_client():
    db = LocalSQLiteDatabase(":memory:")
    app = create_app(db_override=db, start_worker=False)
    client = TestClient(app)
    return client, db


def test_seed_auth_pin_and_profile_switch():
    client, _ = _make_client()
    with client:
        # 1. Profiles seeded with Hüseyin, Dalton, Ata
        res = client.get("/api/auth/profiles")
        assert res.status_code == 200
        body = res.json()
        names = [p["name"] for p in body["profiles"]]
        assert names == ["Hüseyin", "Dalton", "Ata"]
        group_id = body["group"]["id"]
        h_id = body["profiles"][0]["id"]
        d_id = body["profiles"][1]["id"]

        # 2. Protected route without login -> 401
        assert client.get("/api/dashboard").status_code == 401

        # 3. 1-tap login as Hüseyin
        login_res = client.post("/api/auth/login", json={"user_id": h_id, "group_id": group_id})
        assert login_res.status_code == 200
        assert client.get("/api/auth/me").json()["user"]["name"] == "Hüseyin"

        # 4. Set optional 4-digit PIN
        pin_res = client.post("/api/auth/pin", json={"new_pin": "1234"})
        assert pin_res.status_code == 200
        assert pin_res.json()["has_pin"] is True

        # 5. Logout & verify PIN is required
        client.post("/api/auth/logout")
        assert client.get("/api/auth/me").status_code == 401
        no_pin = client.post("/api/auth/login", json={"user_id": h_id, "group_id": group_id})
        assert no_pin.status_code == 403
        bad_pin = client.post("/api/auth/login", json={"user_id": h_id, "group_id": group_id, "pin": "9999"})
        assert bad_pin.status_code == 403
        good_pin = client.post("/api/auth/login", json={"user_id": h_id, "group_id": group_id, "pin": "1234"})
        assert good_pin.status_code == 200

        # 6. Switch profile to Dalton (no PIN)
        client.post("/api/auth/logout")
        d_login = client.post("/api/auth/login", json={"user_id": d_id, "group_id": group_id})
        assert d_login.status_code == 200
        assert client.get("/api/auth/me").json()["user"]["name"] == "Dalton"


def test_shopping_24h_archive_and_restore():
    client, db = _make_client()
    with client:
        profiles = client.get("/api/auth/profiles").json()
        group_id = profiles["group"]["id"]
        h_id = profiles["profiles"][0]["id"]
        client.post("/api/auth/login", json={"user_id": h_id, "group_id": group_id})

        # Create 2 items: one unchecked, one checked
        i1 = client.post("/api/shopping-items", json={"name": "Ekmek", "quantity": "2 adet"}).json()
        i2 = client.post("/api/shopping-items", json={"name": "Süt", "quantity": "1 litre"}).json()
        client.post(f"/api/shopping-items/{i2['id']}/toggle-check")

        # Backdate both created_at to 25 hours ago
        old_iso = (datetime.now(timezone.utc) - timedelta(hours=25)).strftime("%Y-%m-%dT%H:%M:%SZ")
        import asyncio
        asyncio.run(
            db.execute("UPDATE shopping_items SET created_at = ? WHERE id IN (?, ?)", (old_iso, i1["id"], i2["id"]))
        )

        # Listing triggers lazy sweep
        listed = client.get("/api/shopping-items").json()
        assert len(listed["active"]) == 0
        # Unchecked item MUST be archived (NOT purchased)
        assert [x["id"] for x in listed["archived"]] == [i1["id"]]
        # Checked item MUST remain checked (NOT archived)
        assert [x["id"] for x in listed["checked"]] == [i2["id"]]

        # Verify zero purchases were created by archiving
        purchases = client.get("/api/purchases").json()["purchases"]
        assert len(purchases) == 0

        # Restore archived item -> returns to active with fresh timestamp
        restore = client.post(f"/api/shopping-items/{i1['id']}/restore")
        assert restore.status_code == 200
        listed_after = client.get("/api/shopping-items").json()
        assert [x["id"] for x in listed_after["active"]] == [i1["id"]]
        assert len(listed_after["archived"]) == 0


def test_purchase_flow_partial_payment_new_member_and_delete():
    client, _ = _make_client()
    with client:
        profiles = client.get("/api/auth/profiles").json()
        group_id = profiles["group"]["id"]
        h_id = profiles["profiles"][0]["id"]
        d_id = profiles["profiles"][1]["id"]
        a_id = profiles["profiles"][2]["id"]
        client.post("/api/auth/login", json={"user_id": h_id, "group_id": group_id})

        # Add & check shopping items
        item1 = client.post("/api/shopping-items", json={"name": "Peynir"}).json()
        item2 = client.post("/api/shopping-items", json={"name": "Zeytin"}).json()
        client.post(f"/api/shopping-items/{item1['id']}/toggle-check")
        client.post(f"/api/shopping-items/{item2['id']}/toggle-check")

        # Complete purchase: 900 TL paid by Hüseyin, split 3 ways
        p_res = client.post(
            "/api/purchases",
            json={
                "title": "Haftalık Market",
                "total_tl": "900",
                "paid_by": h_id,
                "participant_ids": [h_id, d_id, a_id],
                "shopping_item_ids": [item1["id"], item2["id"]],
                "item_prices": {item1["id"]: "500", item2["id"]: "400"},
            },
        )
        assert p_res.status_code == 201
        purchase_id = p_res.json()["id"]

        # Shopping list is now clear
        sl = client.get("/api/shopping-items").json()
        assert sl["active"] == [] and sl["checked"] == []

        # Verify balances: Dalton & Ata each owe Hüseyin 300 TL
        bal = client.get("/api/payments").json()
        assert bal["total_unpaid_debt_kurus"] == 60000

        # Add 4th member Deniz -> must NOT retroactively affect past purchase
        m4 = client.post("/api/members", json={"name": "Deniz"}).json()
        p_list = client.get("/api/purchases").json()["purchases"]
        assert len(p_list) == 1
        assert p_list[0]["participant_count"] == 3
        assert all(pp["user_id"] != m4["id"] for pp in p_list[0]["participants"])

        # Dalton makes a 100 TL partial payment -> remaining 200 TL
        pay_res = client.post(
            "/api/payments",
            json={"from_user_id": d_id, "to_user_id": h_id, "amount_tl": "100", "note": "Kısmi"},
        )
        assert pay_res.status_code == 201
        pay_id = pay_res.json()["id"]
        bal2 = client.get("/api/payments").json()
        assert bal2["total_unpaid_debt_kurus"] == 50000
        d_summary = next(m for m in bal2["member_summaries"] if m["id"] == d_id)
        assert d_summary["remaining_debt_kurus"] == 20000

        # Delete payment -> Dalton back to 300 TL
        assert client.delete(f"/api/payments/{pay_id}").status_code == 200
        assert client.get("/api/payments").json()["total_unpaid_debt_kurus"] == 60000

        # Delete purchase -> all debts return to 0
        assert client.delete(f"/api/purchases/{purchase_id}").status_code == 200
        assert client.get("/api/payments").json()["total_unpaid_debt_kurus"] == 0


def test_group_isolation_and_notes_crud():
    client_a, _ = _make_client()
    db = LocalSQLiteDatabase(":memory:")
    app = create_app(db_override=db, start_worker=False)
    ca = TestClient(app)
    cb = TestClient(app)
    with ca, cb:
        # Group A (default)
        pa = ca.get("/api/auth/profiles").json()
        ca.post("/api/auth/login", json={"user_id": pa["profiles"][0]["id"], "group_id": pa["group"]["id"]})
        note_a = ca.post("/api/notes", json={"title": "A Notu", "content": "Gizli içerik"}).json()
        item_a = ca.post("/api/shopping-items", json={"name": "A Ürünü"}).json()

        # Group B (new isolated group)
        gb = cb.post("/api/auth/groups", json={"group_name": "B Grubu", "member_names": ["Can", "Ece"]}).json()
        assert gb["group"]["id"] != pa["group"]["id"]

        # B cannot see or mutate A's notes or shopping items
        assert cb.get("/api/notes").json()["notes"] == []
        assert cb.delete(f"/api/notes/{note_a['id']}").status_code == 404
        assert cb.patch(f"/api/notes/{note_a['id']}", json={"content": "Hack"}).status_code == 404
        assert cb.get("/api/shopping-items").json()["active"] == []
        assert cb.delete(f"/api/shopping-items/{item_a['id']}").status_code == 404

        # A can edit and delete its own note
        upd = ca.patch(f"/api/notes/{note_a['id']}", json={"title": "Güncel A", "is_pinned": True})
        assert upd.status_code == 200
        assert ca.get("/api/notes").json()["notes"][0]["title"] == "Güncel A"
        assert ca.delete(f"/api/notes/{note_a['id']}").status_code == 200
        assert ca.get("/api/notes").json()["notes"] == []


def test_same_day_auto_merge_and_manual_merge_day():
    client, _ = _make_client()
    with client:
        profiles = client.get("/api/auth/profiles").json()
        gid = profiles["group"]["id"]
        h_id, d_id, a_id = [p["id"] for p in profiles["profiles"]]
        client.post("/api/auth/login", json={"user_id": h_id, "group_id": gid})

        # Add 2 shopping items and complete back-to-back on same day
        i1 = client.post("/api/shopping-items", json={"name": "Süt", "quantity": "1 lt"}).json()
        client.post(f"/api/shopping-items/{i1['id']}/toggle-check")
        p1 = client.post(
            "/api/purchases",
            json={
                "title": "Süt",
                "total_tl": "300",
                "paid_by": h_id,
                "participant_ids": [h_id, d_id, a_id],
                "shopping_item_ids": [i1["id"]],
                "item_prices": {i1["id"]: "300"},
                "purchased_at": "2026-12-27",
            },
        )
        assert p1.status_code == 201
        assert p1.json()["merged"] is False

        i2 = client.post("/api/shopping-items", json={"name": "Ekmek", "quantity": "2 adet"}).json()
        client.post(f"/api/shopping-items/{i2['id']}/toggle-check")
        p2 = client.post(
            "/api/purchases",
            json={
                "title": "Ekmek",
                "total_tl": "600",
                "paid_by": h_id,
                "participant_ids": [h_id, d_id, a_id],
                "shopping_item_ids": [i2["id"]],
                "item_prices": {i2["id"]: "600"},
                "purchased_at": "2026-12-27",
            },
        )
        assert p2.status_code == 201
        assert p2.json()["merged"] is True
        assert p2.json()["total_kurus"] == 90000

        # Verify ONLY 1 merged purchase exists with 2 items and 300 TL share each
        listed = client.get("/api/purchases").json()
        assert len(listed["purchases"]) == 1
        assert listed["purchases"][0]["total_kurus"] == 90000
        assert len(listed["purchases"][0]["items"]) == 2
        assert {pp["share_kurus"] for pp in listed["purchases"][0]["participants"]} == {30000}
        assert len(listed["daily_groups"]) == 1
        assert listed["daily_groups"][0]["total_kurus"] == 90000
        assert listed["daily_groups"][0]["can_merge"] is False

        # Add a separate same-day receipt (merge_same_day=False)
        p3 = client.post(
            "/api/purchases",
            json={
                "title": "Su",
                "total_tl": "150",
                "paid_by": h_id,
                "participant_ids": [h_id, d_id, a_id],
                "purchased_at": "2026-12-27",
                "merge_same_day": False,
            },
        )
        assert p3.status_code == 201
        listed2 = client.get("/api/purchases").json()
        assert len(listed2["purchases"]) == 2
        assert listed2["daily_groups"][0]["total_kurus"] == 105000
        assert listed2["daily_groups"][0]["can_merge"] is True

        # Manually merge all receipts of 2026-12-27
        mg = client.post("/api/purchases/merge-day", json={"date": "2026-12-27"}).json()
        assert mg["merged_groups"] == 1
        assert mg["merged_purchases"] == 1

        listed3 = client.get("/api/purchases").json()
        assert len(listed3["purchases"]) == 1
        assert listed3["purchases"][0]["total_kurus"] == 105000
        assert len(listed3["purchases"][0]["items"]) == 3
        assert {pp["share_kurus"] for pp in listed3["purchases"][0]["participants"]} == {35000}


def test_edit_purchase_item_and_edit_purchase():
    client, _ = _make_client()
    with client:
        profiles = client.get("/api/auth/profiles").json()
        gid = profiles["group"]["id"]
        h_id, d_id, a_id = [p["id"] for p in profiles["profiles"]]
        client.post("/api/auth/login", json={"user_id": h_id, "group_id": gid})

        i1 = client.post("/api/shopping-items", json={"name": "Peynir", "quantity": "500g"}).json()
        client.post(f"/api/shopping-items/{i1['id']}/toggle-check")
        i2 = client.post("/api/shopping-items", json={"name": "Zeytin", "quantity": "1kg"}).json()
        client.post(f"/api/shopping-items/{i2['id']}/toggle-check")

        p_res = client.post(
            "/api/purchases",
            json={
                "title": "Kahvaltılık",
                "total_tl": "600",
                "paid_by": h_id,
                "participant_ids": [h_id, d_id, a_id],
                "shopping_item_ids": [i1["id"], i2["id"]],
                "item_prices": {i1["id"]: "300", i2["id"]: "300"},
                "purchased_at": "2026-12-27",
            },
        ).json()
        pid = p_res["id"]

        listed = client.get("/api/purchases").json()["purchases"][0]
        peynir = next(it for it in listed["items"] if it["name"] == "Peynir")
        zeytin = next(it for it in listed["items"] if it["name"] == "Zeytin")

        # Edit Peynir: +150 TL -> total becomes 750 TL (250 TL each)
        upd_item = client.patch(
            f"/api/purchases/{pid}/items/{peynir['id']}",
            json={
                "name": "Ezine Peynir",
                "quantity": "1kg",
                "price_tl": "450",
                "adjust_purchase_total": True,
            },
        )
        assert upd_item.status_code == 200
        assert upd_item.json()["purchase_total_kurus"] == 75000
        assert client.get("/api/payments").json()["total_unpaid_debt_kurus"] == 50000

        # Delete Zeytin (300 TL) -> total becomes 450 TL (150 TL each)
        del_item = client.delete(f"/api/purchases/{pid}/items/{zeytin['id']}?adjust_total=true")
        assert del_item.status_code == 200
        assert del_item.json()["purchase_total_kurus"] == 45000
        assert client.get("/api/payments").json()["total_unpaid_debt_kurus"] == 30000

        # Edit purchase itself: change title & total to 900 TL, split between H and D only
        upd_p = client.patch(
            f"/api/purchases/{pid}",
            json={
                "title": "Güncel Kahvaltı",
                "total_tl": "900",
                "participant_ids": [h_id, d_id],
            },
        )
        assert upd_p.status_code == 200
        after = client.get("/api/purchases").json()["purchases"][0]
        assert after["title"] == "Güncel Kahvaltı"
        assert after["total_kurus"] == 90000
        assert after["participant_count"] == 2
        assert client.get("/api/payments").json()["total_unpaid_debt_kurus"] == 45000
