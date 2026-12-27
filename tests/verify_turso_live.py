from __future__ import annotations

import asyncio
from app.db import create_database
from app.schema import init_schema, seed_default_group, new_id, utc_now_iso


async def main() -> None:
    db = create_database()
    try:
        await init_schema(db)
        group_id = await seed_default_group(db)

        tables = await db.fetchall(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
        table_names = [t["name"] for t in tables]
        print(f"Tables ({len(table_names)}): {table_names}")

        required = {
            "users", "groups", "group_members", "sessions", "shopping_items",
            "purchases", "purchase_items", "purchase_participants",
            "expenses", "payments", "notes",
        }
        missing = required - set(table_names)
        assert not missing, f"Missing tables: {missing}"

        members = await db.fetchall(
            """
            SELECT u.id, u.name, u.avatar_color, gm.role
            FROM group_members gm
            JOIN users u ON u.id = gm.user_id
            WHERE gm.group_id = ? AND gm.is_active = 1
            ORDER BY gm.joined_at ASC, gm.rowid ASC
            """,
            (group_id,),
        )
        print("Seeded members:", [m["name"] for m in members])
        assert [m["name"] for m in members] == ["Hüseyin", "Dalton", "Ata"]

        # Quick write -> read -> cleanup transaction round-trip
        note_id = new_id()
        now = utc_now_iso()
        uid = members[0]["id"]
        await db.execute(
            """
            INSERT INTO notes (id, group_id, title, content, created_by, updated_by, is_pinned, created_at, updated_at)
            VALUES (?, ?, 'Turso Probe', 'Bağlantı testi', ?, ?, 0, ?, ?)
            """,
            (note_id, group_id, uid, uid, now, now),
        )
        row = await db.fetchone("SELECT title FROM notes WHERE id = ?", (note_id,))
        assert row and row["title"] == "Turso Probe"
        await db.execute("DELETE FROM notes WHERE id = ?", (note_id,))
        print("Turso live write/read/delete probe: PASSED")
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
