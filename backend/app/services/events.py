"""In-memory run event log (replaces Redis Streams).

The agent run writes events; any number of SSE readers tail them. A reader can
disconnect and resume from its last event id (SSE `Last-Event-ID`), so a page
reload mid-run replays everything and keeps streaming — as long as this process
is still up. Transcripts are also saved to Postgres, so finished chats don't need
the in-memory stream.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass, field
from typing import Any


def _id_num(eid: str) -> int:
    """Parse '12-0' / '0-0' style ids into a comparable integer."""
    try:
        return int(str(eid).split("-", 1)[0])
    except (TypeError, ValueError):
        return 0


@dataclass
class _Stream:
    entries: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    next_seq: int = 1
    condition: asyncio.Condition = field(default_factory=asyncio.Condition)
    expire_at: float | None = None
    expire_task: asyncio.Task[None] | None = None


class EventBus:
    BLOCK_MS = 10_000

    def __init__(self) -> None:
        self._streams: dict[str, _Stream] = {}
        self._lock = asyncio.Lock()

    @staticmethod
    def key(run_id: uuid.UUID | str) -> str:
        return f"roarr:run:{run_id}:events"

    async def _get(self, run_id: uuid.UUID | str, *, create: bool = False) -> _Stream | None:
        key = self.key(run_id)
        async with self._lock:
            stream = self._streams.get(key)
            if stream is None and create:
                stream = _Stream()
                self._streams[key] = stream
            return stream

    async def publish(self, run_id: uuid.UUID | str, event: dict[str, Any]) -> str:
        stream = await self._get(run_id, create=True)
        assert stream is not None
        async with stream.condition:
            eid = f"{stream.next_seq}-0"
            stream.next_seq += 1
            stream.entries.append((eid, event))
            stream.condition.notify_all()
            return eid

    async def read(
        self, run_id: uuid.UUID | str, after: str = "0-0", block_ms: int = BLOCK_MS
    ) -> list[tuple[str, dict[str, Any]]]:
        stream = await self._get(run_id)
        if stream is None:
            if block_ms > 0:
                await asyncio.sleep(min(block_ms, 250) / 1000)
            return []

        after_n = _id_num(after)
        deadline = time.monotonic() + (block_ms / 1000 if block_ms > 0 else 0)

        async with stream.condition:
            while True:
                batch = [(eid, ev) for eid, ev in stream.entries if _id_num(eid) > after_n][:500]
                if batch:
                    return batch
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return []
                try:
                    await asyncio.wait_for(stream.condition.wait(), timeout=remaining)
                except TimeoutError:
                    return []

    async def exists(self, run_id: uuid.UUID | str) -> bool:
        return await self._get(run_id) is not None

    async def expire(self, run_id: uuid.UUID | str, seconds: int) -> None:
        stream = await self._get(run_id)
        if stream is None:
            return
        key = self.key(run_id)
        if stream.expire_task and not stream.expire_task.done():
            stream.expire_task.cancel()
        stream.expire_at = time.monotonic() + max(0, seconds)

        async def _drop() -> None:
            try:
                await asyncio.sleep(max(0, seconds))
            except asyncio.CancelledError:
                return
            async with self._lock:
                current = self._streams.get(key)
                if current is stream:
                    self._streams.pop(key, None)
            async with stream.condition:
                stream.condition.notify_all()

        stream.expire_task = asyncio.create_task(_drop(), name=f"expire-{key}")
