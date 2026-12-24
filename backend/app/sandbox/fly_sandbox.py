"""One Fly Machine per conversation: the agent's code sandbox in production.

Each conversation gets its own Machine (a Firecracker microVM) in a separate Fly app
(SANDBOX_FLY_APP), running the image built from sandbox/ by scripts/deploy-sandbox.sh. The
Machine has no services, so nothing on the internet can reach it, and no secrets. Its
entrypoint (sandbox/init.sh) blocks all outgoing traffic, DNS included, then waits. Commands
arrive through the Machines API's exec call. Each one first opens the firewall to the one
backend address and port in its proxy URL (sandbox/allow-proxy.sh, as root), then runs as the
unprivileged `agent` user, who can't change the firewall. So code reaches the data proxy of the
backend that sent it and nothing else: not the internet, nor other apps on the organization's
private network. Credentials never enter the Machine: the SDK sends the run's capability token
to the data proxy.

A Machine idle for `sandbox_idle_minutes` is suspended, which keeps /workspace (stopping a
Machine resets its disk), and the next command resumes it. A Machine unused for
`sandbox_retention_days`, or running an outdated image, is destroyed; the next command
creates a new one.
"""

import base64
import logging
import os
import re
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import urlsplit

import httpx
from deepagents.backends.protocol import ExecuteResponse, FileDownloadResponse, FileUploadResponse
from deepagents.backends.sandbox import BaseSandbox

from app.config import Settings

log = logging.getLogger(__name__)

API_URL = "https://api.machines.dev/v1"
WORKDIR = "/workspace"
SANDBOX_UID = 1000  # the image's `agent` user (sandbox/Dockerfile)
MAX_EXEC_SECONDS = 600  # the Machines API's limit for one exec
MAX_OUTPUT_CHARS = 60_000
CONVERSATION_KEY = "roarr_conversation"
IMAGE_KEY = "roarr_image"
# Commands get a clean environment; the run's token and the proxy URL are added per call.
BASE_ENV = {
    "HOME": "/home/agent",
    "PATH": "/usr/local/bin:/usr/bin:/bin",
    "LANG": "C.UTF-8",
    "PYTHONPATH": "/opt/roarr",
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONUNBUFFERED": "1",
    "MPLCONFIGDIR": "/tmp",
}


class SandboxUnavailable(Exception):
    pass


class FlyApiError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(f"Fly Machines API returned {status}: {detail}")
        self.status = status


def proxy_url(settings: Settings) -> str:
    """Where code in a sandbox reaches the data proxy: this backend Machine's own private address.
    Not the app's shared name: the run's token lives in this process only. An address rather than
    a name, because the sandbox has no DNS; it is read per command, so a move to a new address
    after a restart is picked up."""
    if settings.sandbox_fly_proxy_url:
        return settings.sandbox_fly_proxy_url.rstrip("/")
    if not (address := os.environ.get("FLY_PRIVATE_IP")):
        return ""
    return f"http://[{address}]:{os.environ.get('PORT', '8000')}"


def _proxy_endpoint(url: str) -> tuple[str, str]:
    """The (IPv6 address, port) the firewall opens for a proxy URL like http://[fdaa:...]:8000."""
    parts = urlsplit(url)
    return parts.hostname or "", str(parts.port or (443 if parts.scheme == "https" else 80))


def _parse_time(value: str | None) -> datetime | None:
    """Fly's RFC 3339 times, which can carry nanoseconds that datetime doesn't take."""
    if not value:
        return None
    value = re.sub(r"(\.\d{6})\d+", r"\1", value).replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _conversation_of(machine: dict[str, Any]) -> str | None:
    return ((machine.get("config") or {}).get("metadata") or {}).get(CONVERSATION_KEY)


class FlyMachines:
    """The Machines API calls the sandbox needs, for one app."""

    def __init__(self, app: str, token: str, transport: httpx.BaseTransport | None = None) -> None:
        # `fly tokens create` prints "FlyV1 fm2_...", a complete header value; other tokens go after "Bearer".
        auth = token if token.startswith("FlyV1 ") else f"Bearer {token}"
        self._http = httpx.Client(
            base_url=f"{API_URL}/apps/{app}",
            headers={"Authorization": auth},
            timeout=httpx.Timeout(30.0, read=MAX_EXEC_SECONDS + 30.0),
            transport=transport,
        )

    def _call(self, method: str, path: str, **kw: Any) -> Any:
        try:
            r = self._http.request(method, path, **kw)
        except httpx.HTTPError as exc:
            raise SandboxUnavailable(f"can't reach the Fly Machines API ({type(exc).__name__})") from exc
        if r.status_code >= 400:
            raise FlyApiError(r.status_code, r.text[:300])
        return r.json() if r.content else None

    def list_machines(self, *, conversation_id: str | None = None, states: str | None = None) -> list[dict[str, Any]]:
        params = {"limit": "1000"}
        if conversation_id:
            params[f"metadata.{CONVERSATION_KEY}"] = conversation_id
        if states:
            params["state"] = states
        return self._call("GET", "/machines", params=params) or []

    def create(self, body: dict[str, Any]) -> dict[str, Any]:
        return self._call("POST", "/machines", json=body)

    def start(self, machine_id: str) -> None:
        self._call("POST", f"/machines/{machine_id}/start")

    def suspend(self, machine_id: str) -> None:
        self._call("POST", f"/machines/{machine_id}/suspend")

    def stop(self, machine_id: str) -> None:
        self._call("POST", f"/machines/{machine_id}/stop")

    def wait(self, machine_id: str, state: str = "started", timeout: int = 60) -> None:
        self._call("GET", f"/machines/{machine_id}/wait", params={"state": state, "timeout": str(timeout)})

    def destroy(self, machine_id: str) -> None:
        self._call("DELETE", f"/machines/{machine_id}", params={"force": "true"})

    def exec(self, machine_id: str, command: list[str], *, timeout: int, stdin: str | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {"command": command, "timeout": timeout}
        if stdin is not None:
            body["stdin"] = stdin
        return self._call("POST", f"/machines/{machine_id}/exec", json=body)


class FlySandboxManager:
    """Finds, creates, wakes, suspends and destroys the conversations' Machines."""

    def __init__(self, settings: Settings, api: Any = None) -> None:
        self.settings = settings
        self._api = api
        self._lock = threading.Lock()
        self._conversation_locks: dict[str, threading.Lock] = {}
        self._machines: dict[str, str] = {}  # conversation id -> Machine id
        self.last_used: dict[str, float] = {}

    def problem(self) -> str | None:
        """Why the sandbox can't run with these settings, or None."""
        s = self.settings
        missing = [
            name
            for name, value in (
                ("SANDBOX_FLY_API_TOKEN", s.sandbox_fly_api_token),
                ("SANDBOX_FLY_IMAGE", s.sandbox_fly_image),
            )
            if not value
        ]
        if missing:
            return f"{' and '.join(missing)} not set"
        if not proxy_url(s):
            return "SANDBOX_FLY_PROXY_URL not set, and this backend isn't running on Fly"
        return None

    @property
    def api(self) -> Any:
        if self._api is None:
            if problem := self.problem():
                raise SandboxUnavailable(problem)
            self._api = FlyMachines(self.settings.sandbox_fly_app, self.settings.sandbox_fly_api_token)
        return self._api

    def _conversation_lock(self, conversation_id: str) -> threading.Lock:
        with self._lock:
            return self._conversation_locks.setdefault(conversation_id, threading.Lock())

    def _forget(self, conversation_id: str) -> None:
        self._machines.pop(conversation_id, None)
        self.last_used.pop(conversation_id, None)

    def machine_for(self, conversation_id: str) -> str:
        """The conversation's Machine id, creating the Machine if it has none on the current image."""
        with self._conversation_lock(conversation_id):
            if machine_id := self._machines.get(conversation_id):
                return machine_id
            image = self.settings.sandbox_fly_image
            for m in self.api.list_machines(conversation_id=conversation_id):
                current = ((m.get("config") or {}).get("metadata") or {}).get(IMAGE_KEY) == image
                if machine_id is None and current and m.get("state") not in ("failed", "destroying", "destroyed"):
                    machine_id = m["id"]
                elif m.get("state") not in ("destroying", "destroyed"):
                    log.info("sandbox %s for %s is outdated or failed; destroying it", m["id"], conversation_id)
                    self._destroy_quietly(m["id"])
            if machine_id is None:
                machine_id = self._create(conversation_id)
            self._machines[conversation_id] = machine_id
            return machine_id

    def _create(self, conversation_id: str) -> str:
        s = self.settings
        body: dict[str, Any] = {
            "name": f"sbx-{conversation_id}",
            "config": {
                "image": s.sandbox_fly_image,
                "guest": {"cpu_kind": "shared", "cpus": s.sandbox_cpus, "memory_mb": s.sandbox_memory_mb},
                # init.sh exits when it can't set the firewall: the Machine then stays down.
                "restart": {"policy": "no"},
                "metadata": {CONVERSATION_KEY: conversation_id, IMAGE_KEY: s.sandbox_fly_image},
            },
        }
        if region := s.sandbox_fly_region or os.environ.get("FLY_REGION"):
            body["region"] = region
        machine_id = self.api.create(body)["id"]
        log.info("created sandbox %s for conversation %s", machine_id, conversation_id)
        self._wait_started(machine_id)
        return machine_id

    def _wait_started(self, machine_id: str) -> None:
        for attempt in range(3):  # the first boot pulls the image; each wait is at most 60s
            try:
                self.api.wait(machine_id, "started", 60)
                return
            except FlyApiError as exc:
                if exc.status != 408 or attempt == 2:
                    raise

    def _wake(self, machine_id: str) -> None:
        """Resume a suspended Machine (or boot a stopped one) and wait until it runs."""
        try:
            self.api.start(machine_id)
        except FlyApiError as exc:
            if exc.status not in (409, 412):  # already starting or started
                raise
        self._wait_started(machine_id)

    def _destroy_quietly(self, machine_id: str) -> None:
        try:
            self.api.destroy(machine_id)
        except (FlyApiError, SandboxUnavailable) as exc:
            log.warning("destroy sandbox %s: %s", machine_id, exc)

    def run(
        self, conversation_id: str, command: list[str], *, timeout: int, stdin: str | None = None
    ) -> dict[str, Any]:
        """Exec `command` in the conversation's Machine, waking or recreating it when needed."""
        for attempt in range(3):
            machine_id = self.machine_for(conversation_id)
            try:
                result = self.api.exec(machine_id, command, timeout=timeout, stdin=stdin)
            except FlyApiError as exc:
                if exc.status == 404:  # destroyed elsewhere: make a new one
                    self._forget(conversation_id)
                    continue
                if exc.status == 412 and attempt < 2:  # suspended or stopped
                    self._wake(machine_id)
                    continue
                raise
            self.last_used[conversation_id] = time.monotonic()
            return result
        raise SandboxUnavailable("the conversation's sandbox didn't start")

    def remove(self, conversation_id: str) -> None:
        """Destroy the conversation's Machine (the conversation was deleted)."""
        self._forget(conversation_id)
        try:
            machines = self.api.list_machines(conversation_id=conversation_id)
        except (FlyApiError, SandboxUnavailable) as exc:
            log.warning("list sandboxes of %s: %s", conversation_id, exc)
            return
        for m in machines:
            self._destroy_quietly(m["id"])

    def reap(self) -> None:
        """Suspend idle Machines and destroy old ones. Runs every few minutes."""
        try:
            self._suspend_idle()
            self._destroy_expired()
        except (FlyApiError, SandboxUnavailable) as exc:
            log.warning("sandbox reaper: %s", exc)

    def _suspend_idle(self) -> None:
        idle_after = self.settings.sandbox_idle_minutes * 60
        now_mono, now = time.monotonic(), datetime.now(UTC)
        for m in self.api.list_machines(states="started"):
            used = self.last_used.get(_conversation_of(m) or "")
            if used is not None:
                idle = now_mono - used
            else:  # unknown to this process (e.g. after a restart): idle since it started
                started = _parse_time(m.get("updated_at"))
                idle = (now - started).total_seconds() if started else idle_after
            if idle < idle_after:
                continue
            try:
                self.api.suspend(m["id"])
            except FlyApiError as exc:
                log.info("suspend sandbox %s failed (%s); stopping it, which clears its files", m["id"], exc)
                self.api.stop(m["id"])

    def _destroy_expired(self) -> None:
        cutoff = datetime.now(UTC) - timedelta(days=self.settings.sandbox_retention_days)
        for m in self.api.list_machines(states="stopped,suspended,failed"):
            updated = _parse_time(m.get("updated_at"))
            if updated is not None and updated < cutoff:
                log.info("destroying sandbox %s, unused since %s", m["id"], updated.date())
                if conversation_id := _conversation_of(m):
                    self._forget(conversation_id)
                self._destroy_quietly(m["id"])


class FlySandbox(BaseSandbox):
    """Deep Agents sandbox backend bound to one conversation's Machine."""

    def __init__(self, manager: FlySandboxManager, conversation_id: str, env: dict[str, str]) -> None:
        self._manager, self._conversation_id, self._env = manager, conversation_id, env

    @property
    def id(self) -> str:
        return f"sbx-{self._conversation_id}"

    def _as_agent(self, argv: list[str]) -> list[str]:
        """Run argv as the unprivileged `agent` user in /workspace with a clean environment.

        exec runs as root; the agent's code must not. While still root, it locks Fly's local API
        socket (init.sh does too, but the socket may appear after it ran) and opens the firewall
        to this command's backend only.
        """
        env = [f"{k}={v}" for k, v in {**BASE_ENV, **self._env}.items()]
        address, port = _proxy_endpoint(self._env.get("ROARR_PROXY_URL", ""))
        return [
            "sh",
            "-c",
            'if [ -e /.fly ]; then chmod go-rwx /.fly; fi; sandbox-allow-proxy "$1" "$2" 2>/dev/null || true; '
            'shift 2; exec "$@"',
            "sh",
            address,
            port,
            "setpriv",
            f"--reuid={SANDBOX_UID}",
            f"--regid={SANDBOX_UID}",
            "--clear-groups",
            "--no-new-privs",
            "env",
            "-i",
            "-C",
            WORKDIR,
            *env,
            *argv,
        ]

    def _run(self, argv: list[str], *, timeout: int, stdin: str | None = None) -> dict[str, Any]:
        return self._manager.run(self._conversation_id, self._as_agent(argv), timeout=timeout, stdin=stdin)

    def execute(self, command: str, *, timeout: int | None = None) -> ExecuteResponse:
        limit = min(timeout or self._manager.settings.sandbox_exec_timeout, MAX_EXEC_SECONDS - 10)
        try:
            res = self._run(["timeout", "--signal=KILL", f"{limit}s", "bash", "-lc", command], timeout=limit + 10)
        except (SandboxUnavailable, FlyApiError) as exc:
            log.warning("sandbox for %s: %s", self._conversation_id, exc)
            return ExecuteResponse(output=f"Sandbox unavailable: {exc}", exit_code=1)
        code = res.get("exit_code")
        text = res.get("stdout") or ""
        if stderr := res.get("stderr"):
            if text and not text.endswith("\n"):
                text += "\n"
            text += "\n".join(f"[stderr] {line}" for line in stderr.splitlines())
        if code == 137:
            text += f"\n[stopped: the command ran longer than {limit}s]"
        truncated = len(text) > MAX_OUTPUT_CHARS
        if truncated:
            text = text[:MAX_OUTPUT_CHARS] + "\n… output truncated; write large results to a file instead."
        return ExecuteResponse(output=text, exit_code=code, truncated=truncated)

    def upload_files(self, files: list[tuple[str, bytes]]) -> list[FileUploadResponse]:
        results = []
        for path, content in files:
            target = _in_workdir(path)
            try:
                res = self._run(
                    ["sh", "-c", 'mkdir -p "$(dirname "$1")" && base64 -d > "$1"', "sh", target],
                    timeout=60,
                    stdin=base64.b64encode(content).decode(),
                )
                error = None if res.get("exit_code") == 0 else "permission_denied"
            except FlyApiError as exc:
                error = "file too large for the sandbox" if exc.status == 413 else str(exc)
            except SandboxUnavailable as exc:
                error = str(exc)
            results.append(FileUploadResponse(path=path, error=error))  # type: ignore[arg-type]
        return results

    def download_files(self, paths: list[str]) -> list[FileDownloadResponse]:
        script = 'if [ -d "$1" ]; then exit 3; elif [ ! -e "$1" ]; then exit 4; else base64 -w0 "$1"; fi'
        results = []
        for path in paths:
            try:
                res = self._run(["sh", "-c", script, "sh", _in_workdir(path)], timeout=60)
            except FlyApiError as exc:
                error = "file too large to read from the sandbox" if exc.status == 413 else str(exc)
                results.append(FileDownloadResponse(path=path, content=None, error=error))  # type: ignore[arg-type]
                continue
            except SandboxUnavailable as exc:
                results.append(FileDownloadResponse(path=path, content=None, error=str(exc)))  # type: ignore[arg-type]
                continue
            code = res.get("exit_code")
            if code == 0:
                results.append(FileDownloadResponse(path=path, content=base64.b64decode(res.get("stdout") or "")))
            else:
                error = {3: "is_directory", 4: "file_not_found"}.get(code, "permission_denied")
                results.append(FileDownloadResponse(path=path, content=None, error=error))  # type: ignore[arg-type]
        return results


def _in_workdir(path: str) -> str:
    p = PurePosixPath(path)
    return str(p if p.is_absolute() else PurePosixPath(WORKDIR) / p)
