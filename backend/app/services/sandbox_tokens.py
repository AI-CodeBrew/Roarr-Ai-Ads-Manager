"""Short-lived capability tokens for code running in the sandbox.

A token is minted when a run starts and revoked when it ends. It identifies the
workspace and only works against the sandbox data proxy (reads), so even if code
in the sandbox prints it, it's useless elsewhere and expires with the run.
"""

import json
import secrets
import uuid
from dataclasses import dataclass

from redis.asyncio import Redis

from app.services.security import hash_token

_PREFIX = "roarr:sbx-token:"


@dataclass(frozen=True)
class SandboxGrant:
    workspace_id: uuid.UUID
    run_id: uuid.UUID


async def mint(redis: Redis, *, workspace_id: uuid.UUID, run_id: uuid.UUID, ttl_seconds: int = 3 * 3600) -> str:
    token = "ksb_" + secrets.token_urlsafe(32)
    await redis.set(_PREFIX + hash_token(token), json.dumps({"w": str(workspace_id), "r": str(run_id)}), ex=ttl_seconds)
    return token


async def resolve(redis: Redis, token: str) -> SandboxGrant | None:
    raw = await redis.get(_PREFIX + hash_token(token))
    if not raw:
        return None
    data = json.loads(raw)
    return SandboxGrant(workspace_id=uuid.UUID(data["w"]), run_id=uuid.UUID(data["r"]))


async def revoke(redis: Redis, token: str) -> None:
    await redis.delete(_PREFIX + hash_token(token))
