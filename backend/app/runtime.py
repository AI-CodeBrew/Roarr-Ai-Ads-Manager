"""Process-wide runtime objects, created in the FastAPI lifespan."""

import asyncio
import logging
import uuid
from collections.abc import Coroutine
from dataclasses import dataclass, field
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.store.base import BaseStore
from redis.asyncio import Redis

from app.services.events import EventBus

log = logging.getLogger(__name__)


@dataclass
class RunTasks:
    """In-process agent runs. Phase 1 runs agents inside the API process (single worker)."""

    _tasks: dict[uuid.UUID, asyncio.Task[Any]] = field(default_factory=dict)

    def start(self, run_id: uuid.UUID, coro: Coroutine[Any, Any, None]) -> None:
        task = asyncio.create_task(coro, name=f"run-{run_id}")
        self._tasks[run_id] = task
        task.add_done_callback(lambda _t: self._tasks.pop(run_id, None))

    def cancel(self, run_id: uuid.UUID) -> bool:
        task = self._tasks.get(run_id)
        if task is None or task.done():
            return False
        task.cancel()
        return True

    async def wait(self, run_id: uuid.UUID) -> None:
        if task := self._tasks.get(run_id):
            await asyncio.gather(task, return_exceptions=True)

    async def shutdown(self) -> None:
        tasks = list(self._tasks.values())
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


@dataclass
class AgentCache:
    """One compiled Deep Agent per chat model, built on first use."""

    checkpointer: BaseCheckpointSaver
    store: BaseStore
    sandbox: Any = None  # ConversationSandbox, or None when the sandbox is off
    override: Any = None  # tests: force a specific compiled agent
    _agents: dict[str, Any] = field(default_factory=dict)

    def get(self, model_id: str) -> Any:
        if self.override is not None:
            return self.override
        if model_id not in self._agents:
            from app.agent.factory import build_agent

            self._agents[model_id] = build_agent(
                checkpointer=self.checkpointer, store=self.store, model_id=model_id, sandbox=self.sandbox
            )
        return self._agents[model_id]


@dataclass
class AppRuntime:
    redis: Redis
    bus: EventBus
    agents: AgentCache
    checkpointer: BaseCheckpointSaver
    store: BaseStore
    tasks: RunTasks
    docker: Any = None  # DockerManager in docker sandbox mode


_runtime: AppRuntime | None = None


def set_runtime(rt: AppRuntime | None) -> None:
    global _runtime
    _runtime = rt


def get_runtime() -> AppRuntime:
    if _runtime is None:
        raise RuntimeError("App runtime not initialised")
    return _runtime
