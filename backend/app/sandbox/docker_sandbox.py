"""One locked-down Docker container per conversation.

The container runs the `roarr-sandbox` image (Python, pandas, the roarr SDK) as an
unprivileged user, with no Linux capabilities, CPU/memory/process limits, and only one
network: an internal Docker network whose sole other member is the sandbox gateway,
which forwards to the backend's data proxy. No internet, no credentials.

Containers are stopped after `sandbox_idle_minutes` without use and started again on
the next command, so files in /workspace survive between turns. The image is tagged with
a hash of sandbox/; when that changes, it is rebuilt and old containers are recreated.
"""

import hashlib
import io
import logging
import os
import tarfile
import threading
import time
from pathlib import Path, PurePosixPath
from typing import Any

from deepagents.backends.protocol import ExecuteResponse, FileDownloadResponse, FileUploadResponse
from deepagents.backends.sandbox import BaseSandbox

from app.config import Settings

log = logging.getLogger(__name__)

SANDBOX_USER = "agent"
WORKDIR = "/workspace"
MAX_OUTPUT_CHARS = 60_000
BUILD_CONTEXT = Path(__file__).resolve().parents[3] / "sandbox"


class SandboxUnavailable(Exception):
    pass


def container_name(conversation_id: str) -> str:
    return f"roarr-sbx-{conversation_id}"


def build_context_hash(root: Path = BUILD_CONTEXT) -> str:
    """Content hash of the sandbox build context (Dockerfile, SDK, ...)."""
    h = hashlib.sha256()
    for path in sorted(p for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        h.update(str(path.relative_to(root)).encode())
        h.update(path.read_bytes())
    return h.hexdigest()[:12]


class DockerManager:
    def __init__(self, settings: Settings, client: Any = None) -> None:
        self.settings = settings
        self._client = client
        self._lock = threading.Lock()
        self.last_used: dict[str, float] = {}
        self._image_tag: str | None = None

    @property
    def image(self) -> str:
        """`roarr-sandbox:<hash>`: a change to sandbox/ means a new image and fresh containers."""
        if self._image_tag is None:
            repo = self.settings.sandbox_image.split(":", 1)[0]
            self._image_tag = f"{repo}:{build_context_hash()}"
        return self._image_tag

    # -- docker plumbing -------------------------------------------------------
    def client(self) -> Any:
        if self._client is not None:
            return self._client
        import docker

        candidates = [None, f"unix://{os.path.expanduser('~/.docker/run/docker.sock')}"]
        for base_url in candidates:
            try:
                c = docker.DockerClient(base_url=base_url) if base_url else docker.from_env()
                c.ping()
                self._client = c
                return c
            except Exception:  # noqa: BLE001 - try the next socket
                continue
        raise SandboxUnavailable(
            "Docker isn't running. Start Docker Desktop, then run "
            "`docker compose up -d sandbox-gateway` in the project folder."
        )

    def ensure_image(self) -> None:
        from docker.errors import ImageNotFound

        try:
            self.client().images.get(self.image)
        except ImageNotFound:
            log.info("building sandbox image %s from %s (takes a minute)", self.image, BUILD_CONTEXT)
            self.client().images.build(path=str(BUILD_CONTEXT), tag=self.image, rm=True)

    def ensure_network(self) -> None:
        from docker.errors import NotFound

        try:
            self.client().networks.get(self.settings.sandbox_network)
        except NotFound:
            raise SandboxUnavailable(
                "The sandbox network isn't set up. Run `docker compose up -d sandbox-gateway` in the project folder."
            ) from None

    def _create(self, conversation_id: str) -> Any:
        self.ensure_image()
        self.ensure_network()
        s = self.settings
        return self.client().containers.run(
            self.image,
            command=["sleep", "infinity"],
            name=container_name(conversation_id),
            detach=True,
            init=True,
            user=SANDBOX_USER,
            working_dir=WORKDIR,
            network=s.sandbox_network,
            mem_limit=s.sandbox_memory,
            nano_cpus=1_000_000_000,
            pids_limit=256,
            cap_drop=["ALL"],
            security_opt=["no-new-privileges"],
            tmpfs={"/tmp": "size=256m"},
            labels={"roarr.sandbox": "1", "roarr.conversation": conversation_id, "roarr.image": self.image},
        )

    def container_for(self, conversation_id: str) -> Any:
        from docker.errors import NotFound

        with self._lock:
            try:
                container = self.client().containers.get(container_name(conversation_id))
                if (container.labels or {}).get("roarr.image") != self.image:
                    log.info("sandbox for %s uses an outdated image; recreating", conversation_id)
                    container.remove(force=True)
                    container = self._create(conversation_id)
            except NotFound:
                container = self._create(conversation_id)
            if container.status != "running":
                container.start()
                container.reload()
            self.last_used[conversation_id] = time.monotonic()
            return container

    def stop_idle(self) -> None:
        cutoff = time.monotonic() - self.settings.sandbox_idle_minutes * 60
        for conversation_id, used in list(self.last_used.items()):
            if used < cutoff:
                self.last_used.pop(conversation_id, None)
                try:
                    self.client().containers.get(container_name(conversation_id)).stop(timeout=5)
                except Exception as exc:  # noqa: BLE001
                    log.debug("stop %s: %s", conversation_id, exc)

    def remove(self, conversation_id: str) -> None:
        self.last_used.pop(conversation_id, None)
        try:
            self.client().containers.get(container_name(conversation_id)).remove(force=True)
        except Exception as exc:  # noqa: BLE001 - already gone or Docker not running
            log.debug("remove %s: %s", conversation_id, exc)


class DockerSandbox(BaseSandbox):
    """Deep Agents sandbox backend bound to one conversation's container."""

    def __init__(self, manager: DockerManager, conversation_id: str, env: dict[str, str]) -> None:
        self._manager, self._conversation_id, self._env = manager, conversation_id, env

    @property
    def id(self) -> str:
        return container_name(self._conversation_id)

    def _exec(self, cmd: list[str]) -> tuple[int, bytes]:
        container = self._manager.container_for(self._conversation_id)
        result = container.exec_run(cmd, environment=self._env, workdir=WORKDIR, user=SANDBOX_USER, demux=False)
        return result.exit_code, result.output or b""

    def execute(self, command: str, *, timeout: int | None = None) -> ExecuteResponse:
        limit = timeout or self._manager.settings.sandbox_exec_timeout
        try:
            code, out = self._exec(["timeout", "--signal=KILL", f"{limit}s", "bash", "-lc", command])
        except SandboxUnavailable as exc:
            return ExecuteResponse(output=f"Sandbox unavailable: {exc}", exit_code=1)
        text = out.decode("utf-8", "replace")
        if code == 137:
            text += f"\n[stopped: the command ran longer than {limit}s]"
        truncated = len(text) > MAX_OUTPUT_CHARS
        if truncated:
            text = text[:MAX_OUTPUT_CHARS] + "\n… output truncated; write large results to a file instead."
        return ExecuteResponse(output=text, exit_code=code, truncated=truncated)

    def upload_files(self, files: list[tuple[str, bytes]]) -> list[FileUploadResponse]:
        results = []
        for path, content in files:
            p = PurePosixPath(path)
            if not p.is_absolute():
                p = PurePosixPath(WORKDIR) / p
            try:
                self._exec(["mkdir", "-p", str(p.parent)])
                buf = io.BytesIO()
                with tarfile.open(fileobj=buf, mode="w") as tar:
                    info = tarfile.TarInfo(name=p.name)
                    info.size, info.mode, info.mtime = len(content), 0o644, int(time.time())
                    info.uid = info.gid = 1000
                    info.uname = info.gname = SANDBOX_USER
                    tar.addfile(info, io.BytesIO(content))
                ok = self._manager.container_for(self._conversation_id).put_archive(str(p.parent), buf.getvalue())
                results.append(FileUploadResponse(path=path, error=None if ok else "permission_denied"))
            except SandboxUnavailable as exc:
                results.append(FileUploadResponse(path=path, error=str(exc)))
        return results

    def download_files(self, paths: list[str]) -> list[FileDownloadResponse]:
        from docker.errors import NotFound

        results = []
        for path in paths:
            try:
                stream, stat = self._manager.container_for(self._conversation_id).get_archive(path)
                if stat.get("mode", 0) & (1 << 31):  # Go os.ModeDir bit in Docker's stat
                    results.append(FileDownloadResponse(path=path, content=None, error="is_directory"))
                    continue
                with tarfile.open(fileobj=io.BytesIO(b"".join(stream))) as tar:
                    member = next((m for m in tar.getmembers() if m.isfile()), None)
                    data = tar.extractfile(member).read() if member else None  # type: ignore[union-attr]
                results.append(
                    FileDownloadResponse(path=path, content=data, error=None if data is not None else "is_directory")
                )
            except NotFound:
                results.append(FileDownloadResponse(path=path, content=None, error="file_not_found"))
            except SandboxUnavailable as exc:
                results.append(FileDownloadResponse(path=path, content=None, error=str(exc)))
        return results
