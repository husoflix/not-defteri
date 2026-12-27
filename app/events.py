from __future__ import annotations

import asyncio
import json
from collections import defaultdict
from typing import Any


class GroupEventBroker:
    """In-memory Server-Sent Events pub/sub broker partitioned by group_id."""

    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue[str]]] = defaultdict(set)

    def subscribe(self, group_id: str) -> asyncio.Queue[str]:
        queue: asyncio.Queue[str] = asyncio.Queue(maxsize=64)
        self._subscribers[group_id].add(queue)
        return queue

    def unsubscribe(self, group_id: str, queue: asyncio.Queue[str]) -> None:
        subs = self._subscribers.get(group_id)
        if not subs:
            return
        subs.discard(queue)
        if not subs:
            self._subscribers.pop(group_id, None)

    def publish(self, group_id: str, event_type: str, payload: dict[str, Any] | None = None) -> None:
        subs = self._subscribers.get(group_id)
        if not subs:
            return
        data = json.dumps(payload or {}, ensure_ascii=False)
        message = f"event: {event_type}\ndata: {data}\n\n"
        stale: list[asyncio.Queue[str]] = []
        for queue in list(subs):
            try:
                queue.put_nowait(message)
            except asyncio.QueueFull:
                stale.append(queue)
        for q in stale:
            self.unsubscribe(group_id, q)


broker = GroupEventBroker()
