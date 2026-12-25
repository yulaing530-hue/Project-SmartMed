from __future__ import annotations

import asyncio
import json
from typing import Any, AsyncIterator

from server.config import (
    SSE_HEARTBEAT_SECONDS,
    SSE_MAX_SUBSCRIBERS_PER_DEVICE,
    SSE_QUEUE_MAXSIZE,
)


def format_sse_frame(event_id: int, event_type: str, data: dict[str, Any]) -> str:
    payload = json.dumps(data, ensure_ascii=False)
    return f"id: {event_id}\nevent: {event_type}\ndata: {payload}\n\n"


class EventBroker:
    """In-memory per-device SSE fan-out broker with bounded queues and clean shutdown."""

    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue[dict[str, Any]]]] = {}
        self._shutdown = asyncio.Event()

    def reset_shutdown(self) -> None:
        self._shutdown = asyncio.Event()

    def shutdown(self) -> None:
        self._shutdown.set()

    def subscribe(self, device_id: str) -> asyncio.Queue[dict[str, Any]]:
        subs = self._subscribers.setdefault(device_id, set())
        if len(subs) >= SSE_MAX_SUBSCRIBERS_PER_DEVICE:
            # Drop one oldest subscriber queue reference to bound memory
            subs.pop()
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=SSE_QUEUE_MAXSIZE)
        subs.add(q)
        return q

    def unsubscribe(self, device_id: str, q: asyncio.Queue[dict[str, Any]]) -> None:
        subs = self._subscribers.get(device_id)
        if not subs:
            return
        subs.discard(q)
        if not subs:
            self._subscribers.pop(device_id, None)

    def publish_sync(self, device_id: str, event: dict[str, Any]) -> None:
        subs = list(self._subscribers.get(device_id, ()))
        for q in subs:
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                pass

    async def stream(
        self,
        device_id: str,
        replay_events: list[dict[str, Any]] | None = None,
    ) -> AsyncIterator[str]:
        q = self.subscribe(device_id)
        try:
            yield ": connected\n\n"
            for ev in replay_events or []:
                yield format_sse_frame(ev["id"], ev["event_type"], ev)
            while not self._shutdown.is_set():
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=SSE_HEARTBEAT_SECONDS)
                    yield format_sse_frame(ev["id"], ev["event_type"], ev)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            self.unsubscribe(device_id, q)


broker = EventBroker()
