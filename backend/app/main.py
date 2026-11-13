import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.store.postgres.aio import AsyncPostgresStore
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from redis.asyncio import Redis

from app.agent.runner import fail_orphaned_runs
from app.api import auth, connectors, conversations, files, members, models, runs, sandbox_proxy, usage, workspaces
from app.config import get_settings
from app.db.session import engine
from app.runtime import AgentCache, AppRuntime, RunTasks, set_runtime
from app.sandbox.backend import ConversationSandbox
from app.sandbox.docker_sandbox import DockerManager
from app.services.events import EventBus

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    # redis-py 8 defaults socket_timeout to 5s; SSE readers block on XREAD for up to
    # EventBus.BLOCK_MS, so the socket must wait longer than that.
    redis = Redis.from_url(
        settings.redis_url,
        decode_responses=True,
        socket_timeout=30,
        socket_connect_timeout=5,
        health_check_interval=30,
    )
    pool = AsyncConnectionPool(
        settings.checkpoint_db_url,
        min_size=1,
        max_size=10,
        open=False,
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
    )
    await pool.open()
    checkpointer = AsyncPostgresSaver(pool)  # type: ignore[arg-type]
    store = AsyncPostgresStore(pool)  # type: ignore[arg-type]
    await checkpointer.setup()
    await store.setup()

    docker = DockerManager(settings) if settings.sandbox_mode == "docker" else None
    sandbox = ConversationSandbox(settings, docker) if settings.sandbox_mode != "off" else None
    rt = AppRuntime(
        redis=redis,
        bus=EventBus(redis),
        agents=AgentCache(checkpointer=checkpointer, store=store, sandbox=sandbox),
        checkpointer=checkpointer,
        store=store,
        tasks=RunTasks(),
        docker=docker,
    )
    set_runtime(rt)
    await fail_orphaned_runs(rt)

    async def stop_idle_sandboxes() -> None:
        while True:
            await asyncio.sleep(300)
            with contextlib.suppress(Exception):
                await asyncio.to_thread(docker.stop_idle)  # type: ignore[union-attr]

    reaper = asyncio.create_task(stop_idle_sandboxes()) if docker else None
    try:
        yield
    finally:
        if reaper:
            reaper.cancel()
        await rt.tasks.shutdown()
        set_runtime(None)
        await pool.close()
        await redis.aclose()
        await engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(title="Roarr API", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=get_settings().cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    for module in (auth, connectors, conversations, files, members, models, runs, sandbox_proxy, usage, workspaces):
        app.include_router(module.router, prefix="/api")

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
