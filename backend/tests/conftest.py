import os

# Configure before the app is imported.
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://roarr:roarr@localhost:5434/roarr_ai_test")
os.environ.setdefault("REDIS_URL", "redis://localhost:6380/15")
os.environ["MODEL"] = "scripted:demo"
os.environ["MODEL_CATALOG_VERIFY"] = "false"
os.environ["CONNECTOR_VERIFY"] = "false"  # tests that check it turn it on with faked platform calls
os.environ["SANDBOX_MODE"] = "local"  # docker isn't available in CI; DockerSandbox has its own unit tests
os.environ["SANDBOX_LOCAL_ROOT"] = __import__("tempfile").mkdtemp(prefix="roarr-test-sbx-")
# Never use real provider keys from ../.env in tests.
for _key in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "DEEPSEEK_API_KEY", "EXA_API_KEY"):
    os.environ[_key] = ""
os.environ["SCRIPTED_DELAY"] = "0"
os.environ["REVIEW_RENDERS"] = "false"  # tests that check the review turn it on with a fake reviewer

import json  # noqa: E402
from collections.abc import AsyncIterator  # noqa: E402
from typing import Any  # noqa: E402

import pytest  # noqa: E402
from alembic.config import Config  # noqa: E402
from asgi_lifespan import LifespanManager  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from alembic import command  # noqa: E402
from app.db.session import engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _migrate() -> None:
    import asyncio

    async def reset() -> None:
        async with engine.begin() as conn:
            await conn.execute(text("DROP SCHEMA public CASCADE"))
            await conn.execute(text("CREATE SCHEMA public"))
        await engine.dispose()

    asyncio.run(reset())
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head")


@pytest.fixture(autouse=True)
async def _clean() -> AsyncIterator[None]:
    yield
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "TRUNCATE users, organizations, organization_members, workspaces, workspace_members, sessions, "
                "connector_credentials, conversations, messages, runs, approvals CASCADE"
            )
        )


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    async with LifespanManager(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            yield c


async def signup(client: AsyncClient, email: str = "sara@store.com", name: str = "Sara Khan") -> dict[str, Any]:
    r = await client.post(
        "/api/auth/signup",
        json={"name": name, "email": email, "password": "correct-horse", "confirm_password": "correct-horse"},
    )
    assert r.status_code == 201, r.text
    return r.json()


async def read_events(client: AsyncClient, run_id: str, headers: dict[str, str] | None = None) -> list[dict[str, Any]]:
    events = []
    async with client.stream("GET", f"/api/runs/{run_id}/events", headers=headers or {}) as r:
        assert r.status_code == 200
        async for line in r.aiter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
    return events


async def read_events_with_ids(client: AsyncClient, run_id: str) -> list[tuple[str, dict[str, Any]]]:
    out, eid = [], None
    async with client.stream("GET", f"/api/runs/{run_id}/events") as r:
        async for line in r.aiter_lines():
            if line.startswith("id: "):
                eid = line[4:]
            elif line.startswith("data: "):
                out.append((eid, json.loads(line[6:])))
    return out
