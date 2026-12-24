"""The agent's filesystem + `execute` tool, bound to the current conversation's sandbox.

Deep Agents compiles one graph per model, but each conversation needs its own sandbox
and each run its own data-proxy token. `ConversationSandbox` resolves both at call time
from the LangGraph runtime context (RunContext) and delegates to:

  fly     FlySandbox: one Fly Machine per conversation (isolated; production)
  local   LocalShellBackend in a per-conversation temp folder (NOT isolated; development and tests)
"""

import logging
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

from deepagents.backends import FilesystemBackend
from deepagents.backends.local_shell import LocalShellBackend
from deepagents.backends.protocol import (
    DeleteResult,
    EditResult,
    FileUploadResponse,
    SandboxBackendProtocol,
    WriteResult,
)
from langgraph.runtime import get_runtime

from app.config import Settings
from app.sandbox.fly_sandbox import FlySandbox, FlySandboxManager, proxy_url

log = logging.getLogger(__name__)

# Local mode puts this on PYTHONPATH: the repo's sandbox/sdk in development, /sandbox/sdk in the
# backend image (copied there by backend/Dockerfile).
SDK_PATH = Path(__file__).resolve().parents[3] / "sandbox" / "sdk"


class ConversationSandbox(SandboxBackendProtocol):
    def __init__(self, settings: Settings, fly: FlySandboxManager | None = None) -> None:
        self.settings = settings
        self.fly = fly
        if settings.sandbox_mode == "local" and not (SDK_PATH / "roarr" / "__init__.py").is_file():
            log.error("roarr SDK not found at %s: the agent can't read store or ad data", SDK_PATH)

    @property
    def id(self) -> str:
        return "roarr-sandbox"

    def _target(self) -> SandboxBackendProtocol:
        ctx = get_runtime().context
        if self.settings.sandbox_mode == "fly":
            if self.fly is None:
                raise RuntimeError("Fly sandbox manager missing")
            env = {"ROARR_TOKEN": ctx.sandbox_token, "ROARR_PROXY_URL": proxy_url(self.settings)}
            return FlySandbox(self.fly, ctx.conversation_id, env)
        env = {"ROARR_TOKEN": ctx.sandbox_token, "ROARR_PROXY_URL": self.settings.sandbox_proxy_url}
        root = Path(self.settings.sandbox_local_root or Path(tempfile.gettempdir()) / "roarr-sandboxes")
        workdir = root / ctx.conversation_id
        workdir.mkdir(parents=True, exist_ok=True)
        env |= {
            "PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ.get('PATH', '')}",
            "PYTHONPATH": str(SDK_PATH),
            "HOME": str(workdir),
            "LANG": "C.UTF-8",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        return LocalShellBackend(
            root_dir=workdir, virtual_mode=True, env=env, inherit_env=False, timeout=self.settings.sandbox_exec_timeout
        )

    # Everything below forwards to the conversation's sandbox.
    def ls(self, *a: Any, **k: Any) -> Any:
        return self._target().ls(*a, **k)

    async def als(self, *a: Any, **k: Any) -> Any:
        return await self._target().als(*a, **k)

    def read(self, *a: Any, **k: Any) -> Any:
        return self._target().read(*a, **k)

    async def aread(self, *a: Any, **k: Any) -> Any:
        return await self._target().aread(*a, **k)

    def grep(self, *a: Any, **k: Any) -> Any:
        return self._target().grep(*a, **k)

    async def agrep(self, *a: Any, **k: Any) -> Any:
        return await self._target().agrep(*a, **k)

    def glob(self, *a: Any, **k: Any) -> Any:
        return self._target().glob(*a, **k)

    async def aglob(self, *a: Any, **k: Any) -> Any:
        return await self._target().aglob(*a, **k)

    def write(self, *a: Any, **k: Any) -> Any:
        return self._target().write(*a, **k)

    async def awrite(self, *a: Any, **k: Any) -> Any:
        return await self._target().awrite(*a, **k)

    def edit(self, *a: Any, **k: Any) -> Any:
        return self._target().edit(*a, **k)

    async def aedit(self, *a: Any, **k: Any) -> Any:
        return await self._target().aedit(*a, **k)

    def delete(self, *a: Any, **k: Any) -> Any:
        return self._target().delete(*a, **k)

    async def adelete(self, *a: Any, **k: Any) -> Any:
        return await self._target().adelete(*a, **k)

    def upload_files(self, *a: Any, **k: Any) -> Any:
        return self._target().upload_files(*a, **k)

    async def aupload_files(self, *a: Any, **k: Any) -> Any:
        return await self._target().aupload_files(*a, **k)

    def download_files(self, *a: Any, **k: Any) -> Any:
        return self._target().download_files(*a, **k)

    async def adownload_files(self, *a: Any, **k: Any) -> Any:
        return await self._target().adownload_files(*a, **k)

    def execute(self, command: str, *, timeout: int | None = None) -> Any:
        return self._target().execute(command, timeout=timeout)

    async def aexecute(self, command: str, *, timeout: int | None = None) -> Any:  # noqa: ASYNC109
        return await self._target().aexecute(command, timeout=timeout)


class ReadOnlyFilesystemBackend(FilesystemBackend):
    """Skills are read by the agent but must never be edited by it."""

    _DENIED = "This location is read-only."

    def write(self, file_path: str, content: str) -> WriteResult:
        return WriteResult(error=self._DENIED)

    async def awrite(self, file_path: str, content: str) -> WriteResult:
        return WriteResult(error=self._DENIED)

    def edit(self, file_path: str, *a: Any, **k: Any) -> EditResult:
        return EditResult(error=self._DENIED)

    async def aedit(self, file_path: str, *a: Any, **k: Any) -> EditResult:
        return EditResult(error=self._DENIED)

    def delete(self, file_path: str) -> DeleteResult:
        return DeleteResult(error=self._DENIED)

    async def adelete(self, file_path: str) -> DeleteResult:
        return DeleteResult(error=self._DENIED)

    def upload_files(self, files: list[tuple[str, bytes]]) -> list[FileUploadResponse]:
        return [FileUploadResponse(path=p, error="permission_denied") for p, _ in files]

    async def aupload_files(self, files: list[tuple[str, bytes]]) -> list[FileUploadResponse]:
        return self.upload_files(files)
