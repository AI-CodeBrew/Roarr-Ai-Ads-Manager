"""Run event log on Redis Streams.

The agent run writes events; any number of SSE readers tail them. A reader can
disconnect and resume from its last event id (SSE `Last-Event-ID`), so a page
reload mid-run replays everything and keeps streaming.
"""

import json
import uuid
from typing import Any

from redis.asyncio import Redis


class EventBus:
    BLOCK_MS = 10_000  # must stay well below the Redis client's socket_timeout

    def __init__(self, redis: Redis) -> None:
        self.redis = redis

    @staticmethod
    def key(run_id: uuid.UUID | str) -> str:
        return f"kluck:run:{run_id}:events"

    async def publish(self, run_id: uuid.UUID | str, event: dict[str, Any]) -> str:
        return await self.redis.xadd(self.key(run_id), {"e": json.dumps(event, default=str)})

    async def read(
        self, run_id: uuid.UUID | str, after: str = "0-0", block_ms: int = BLOCK_MS
    ) -> list[tuple[str, dict[str, Any]]]:
        res = await self.redis.xread({self.key(run_id): after}, block=block_ms, count=500)
        return [(eid, json.loads(fields["e"])) for _key, entries in res or [] for eid, fields in entries]

    async def exists(self, run_id: uuid.UUID | str) -> bool:
        return bool(await self.redis.exists(self.key(run_id)))

    async def expire(self, run_id: uuid.UUID | str, seconds: int) -> None:
        await self.redis.expire(self.key(run_id), seconds)
