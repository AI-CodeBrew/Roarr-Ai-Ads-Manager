"""Short-lived capability tokens for code running in the sandbox.

A token is minted when a run starts and revoked when it ends. It identifies the
workspace and only works against the sandbox data proxy (reads), so even if code
in the sandbox prints it, it's useless elsewhere and expires with the run.

Stored in-process (no Redis). Fine for the single-worker API.
"""

from __future__ import annotations

import secrets
import time
import uuid
from dataclasses import dataclass

from app.services.security import hash_token


@dataclass(frozen=True)
class SandboxGrant:
    workspace_id: uuid.UUID
    run_id: uuid.UUID


@dataclass
class _Entry:
    grant: SandboxGrant
    expires_at: float


_store: dict[str, _Entry] = {}


def _purge_expired() -> None:
    now = time.monotonic()
    dead = [k for k, e in _store.items() if e.expires_at <= now]
    for k in dead:
        _store.pop(k, None)


async def mint(*, workspace_id: uuid.UUID, run_id: uuid.UUID, ttl_seconds: int = 3 * 3600) -> str:
    _purge_expired()
    token = "ksb_" + secrets.token_urlsafe(32)
    _store[hash_token(token)] = _Entry(
        grant=SandboxGrant(workspace_id=workspace_id, run_id=run_id),
        expires_at=time.monotonic() + ttl_seconds,
    )
    return token


async def resolve(token: str) -> SandboxGrant | None:
    _purge_expired()
    entry = _store.get(hash_token(token))
    return entry.grant if entry else None


async def revoke(token: str) -> None:
    _store.pop(hash_token(token), None)


def active_count() -> int:
    """Test helper: number of non-expired tokens currently held."""
    _purge_expired()
    return len(_store)
