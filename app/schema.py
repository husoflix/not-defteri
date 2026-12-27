from __future__ import annotations

import uuid
from datetime import datetime, timezone

from app.db import Database, DatabaseError


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_id() -> str:
    return uuid.uuid4().hex


SCHEMA_STATEMENTS: list[str] = [
    """
    CREATE TABLE IF NOT EXISTS users (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        avatar_color TEXT NOT NULL,
        pin_hash TEXT,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS groups (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        invite_code TEXT NOT NULL UNIQUE,
        is_default INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS group_members (
        id TEXT PRIMARY KEY,
        group_id TEXT NOT NULL,
        user_id TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'member',
        is_active INTEGER NOT NULL DEFAULT 1,
        joined_at TEXT NOT NULL,
        UNIQUE(group_id, user_id),
        FOREIGN KEY (group_id) REFERENCES groups(id) ON DELETE CASCADE,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sessions (
        token_hash TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        group_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
        FOREIGN KEY (group_id) REFERENCES groups(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS shopping_items (
        id TEXT PRIMARY KEY,
        group_id TEXT NOT NULL,
        name TEXT NOT NULL,
        quantity TEXT,
        description TEXT,
        created_by TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'active',
        checked_by TEXT,
        checked_at TEXT,
        archived_at TEXT,
        purchase_id TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (group_id) REFERENCES groups(id) ON DELETE CASCADE,
        FOREIGN KEY (created_by) REFERENCES users(id),
        FOREIGN KEY (checked_by) REFERENCES users(id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS purchases (
        id TEXT PRIMARY KEY,
        group_id TEXT NOT NULL,
        title TEXT NOT NULL,
        total_kurus INTEGER NOT NULL,
        paid_by TEXT NOT NULL,
        purchased_at TEXT NOT NULL,
        created_by TEXT NOT NULL,
        notes TEXT,
        created_at TEXT NOT NULL,
        FOREIGN KEY (group_id) REFERENCES groups(id) ON DELETE CASCADE,
        FOREIGN KEY (paid_by) REFERENCES users(id),
        FOREIGN KEY (created_by) REFERENCES users(id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS purchase_items (
        id TEXT PRIMARY KEY,
        purchase_id TEXT NOT NULL,
        shopping_item_id TEXT,
        name TEXT NOT NULL,
        quantity TEXT,
        description TEXT,
        price_kurus INTEGER,
        purchased_by TEXT NOT NULL,
        purchased_at TEXT NOT NULL,
        FOREIGN KEY (purchase_id) REFERENCES purchases(id) ON DELETE CASCADE,
        FOREIGN KEY (purchased_by) REFERENCES users(id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS purchase_participants (
        id TEXT PRIMARY KEY,
        purchase_id TEXT NOT NULL,
        user_id TEXT NOT NULL,
        share_kurus INTEGER NOT NULL,
        UNIQUE(purchase_id, user_id),
        FOREIGN KEY (purchase_id) REFERENCES purchases(id) ON DELETE CASCADE,
        FOREIGN KEY (user_id) REFERENCES users(id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS expenses (
        id TEXT PRIMARY KEY,
        group_id TEXT NOT NULL,
        purchase_id TEXT NOT NULL UNIQUE,
        title TEXT NOT NULL,
        amount_kurus INTEGER NOT NULL,
        paid_by TEXT NOT NULL,
        expense_date TEXT NOT NULL,
        created_at TEXT NOT NULL,
        FOREIGN KEY (group_id) REFERENCES groups(id) ON DELETE CASCADE,
        FOREIGN KEY (purchase_id) REFERENCES purchases(id) ON DELETE CASCADE,
        FOREIGN KEY (paid_by) REFERENCES users(id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS payments (
        id TEXT PRIMARY KEY,
        group_id TEXT NOT NULL,
        from_user_id TEXT NOT NULL,
        to_user_id TEXT NOT NULL,
        amount_kurus INTEGER NOT NULL,
        note TEXT,
        paid_at TEXT NOT NULL,
        created_by TEXT NOT NULL,
        created_at TEXT NOT NULL,
        FOREIGN KEY (group_id) REFERENCES groups(id) ON DELETE CASCADE,
        FOREIGN KEY (from_user_id) REFERENCES users(id),
        FOREIGN KEY (to_user_id) REFERENCES users(id),
        FOREIGN KEY (created_by) REFERENCES users(id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS notes (
        id TEXT PRIMARY KEY,
        group_id TEXT NOT NULL,
        title TEXT,
        content TEXT NOT NULL,
        created_by TEXT NOT NULL,
        updated_by TEXT NOT NULL,
        is_pinned INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (group_id) REFERENCES groups(id) ON DELETE CASCADE,
        FOREIGN KEY (created_by) REFERENCES users(id),
        FOREIGN KEY (updated_by) REFERENCES users(id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_shopping_group_status ON shopping_items(group_id, status, created_at)",
    "CREATE INDEX IF NOT EXISTS idx_purchases_group_date ON purchases(group_id, purchased_at)",
    "CREATE INDEX IF NOT EXISTS idx_payments_group_date ON payments(group_id, paid_at)",
    "CREATE INDEX IF NOT EXISTS idx_notes_group_pinned ON notes(group_id, is_pinned, updated_at)",
    "CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id)",
]

DEFAULT_MEMBERS = [
    ("Hüseyin", "#48A6B8", "admin"),
    ("Dalton", "#52B788", "member"),
    ("Ata", "#5B9BD5", "member"),
]


async def init_schema(db: Database) -> None:
    await db.execute_batch([stmt.strip() for stmt in SCHEMA_STATEMENTS])


async def seed_default_group(db: Database) -> str:
    existing = await db.fetchone("SELECT id FROM groups WHERE is_default = 1 LIMIT 1")
    if existing:
        return existing["id"]

    now = utc_now_iso()
    group_id = new_id()
    invite_code = "ORTAK-345"

    # Guard invite_code uniqueness in rare case another group took it
    code_taken = await db.fetchone("SELECT id FROM groups WHERE invite_code = ?", (invite_code,))
    if code_taken:
        invite_code = f"ORTAK-{uuid.uuid4().hex[:6].upper()}"

    tx: list[tuple[str, tuple]] = [
        (
            "INSERT INTO groups (id, name, invite_code, is_default, created_at) VALUES (?, ?, ?, 1, ?)",
            (group_id, "Ortak Not Defterimiz", invite_code, now),
        )
    ]

    for name, color, role in DEFAULT_MEMBERS:
        user_id = new_id()
        member_id = new_id()
        tx.append(
            (
                "INSERT INTO users (id, name, avatar_color, pin_hash, created_at) VALUES (?, ?, ?, NULL, ?)",
                (user_id, name, color, now),
            )
        )
        tx.append(
            (
                "INSERT INTO group_members (id, group_id, user_id, role, is_active, joined_at) VALUES (?, ?, ?, ?, 1, ?)",
                (member_id, group_id, user_id, role, now),
            )
        )

    try:
        await db.execute_tx(tx)
    except DatabaseError:
        existing = await db.fetchone("SELECT id FROM groups WHERE is_default = 1 LIMIT 1")
        if existing:
            return existing["id"]
        raise
    return group_id
