from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from app import config
from app.db import Database
from app.events import broker

logger = logging.getLogger(__name__)


async def sweep_expired_shopping_items(
    db: Database,
    group_id: str | None = None,
    now: datetime | None = None,
) -> int:
    """Move unchecked 'active' shopping items older than 24h into 'archived'.

    IMPORTANT: Only status = 'active' rows are archived.
    'checked' and 'purchased' rows are NEVER auto-archived.
    """
    current = now or datetime.now(timezone.utc)
    cutoff_iso = (current - timedelta(hours=config.ARCHIVE_HOURS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    now_iso = current.strftime("%Y-%m-%dT%H:%M:%SZ")

    if group_id:
        expired = await db.fetchall(
            """
            SELECT id FROM shopping_items
            WHERE group_id = ? AND status = 'active' AND created_at <= ?
            """,
            (group_id, cutoff_iso),
        )
        if not expired:
            return 0
        affected = await db.execute(
            """
            UPDATE shopping_items
            SET status = 'archived', archived_at = ?, updated_at = ?
            WHERE group_id = ? AND status = 'active' AND created_at <= ?
            """,
            (now_iso, now_iso, group_id, cutoff_iso),
        )
        if affected > 0:
            broker.publish(group_id, "shopping_updated", {"archived_count": affected})
        return affected

    expired_groups = await db.fetchall(
        """
        SELECT DISTINCT group_id FROM shopping_items
        WHERE status = 'active' AND created_at <= ?
        """,
        (cutoff_iso,),
    )
    if not expired_groups:
        return 0

    affected = await db.execute(
        """
        UPDATE shopping_items
        SET status = 'archived', archived_at = ?, updated_at = ?
        WHERE status = 'active' AND created_at <= ?
        """,
        (now_iso, now_iso, cutoff_iso),
    )
    if affected > 0:
        for row in expired_groups:
            broker.publish(row["group_id"], "shopping_updated", {"auto_archived": True})
    return affected


async def archive_worker_loop(db: Database) -> None:
    """Background task running every 60s to archive expired unchecked items."""
    while True:
        try:
            count = await sweep_expired_shopping_items(db)
            if count > 0:
                logger.info("Auto-archived %d expired shopping item(s).", count)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Archive sweep error: %s", exc)
        await asyncio.sleep(config.ARCHIVE_SWEEP_INTERVAL_SECONDS)
