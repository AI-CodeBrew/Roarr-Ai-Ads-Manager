"""The Fly sandbox: one locked-down Machine per conversation, driven through the Machines API (faked here)."""

import base64
import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.config import Settings
from app.sandbox.fly_sandbox import (
    CONVERSATION_KEY,
    IMAGE_KEY,
    FlyApiError,
    FlyMachines,
    FlySandbox,
    FlySandboxManager,
    _proxy_endpoint,
    proxy_url,
)

IMAGE = "registry.fly.io/roarr-sandbox:sbx-new"
SANDBOX_DIR = Path(__file__).resolve().parents[2] / "sandbox"


def fly_settings(**kw: Any) -> Settings:
    return Settings(
        sandbox_mode="fly",
        sandbox_fly_api_token="FlyV1 fm2_test",
        sandbox_fly_image=IMAGE,
        sandbox_fly_proxy_url="http://[fdaa::2]:8000",
        **kw,
    )


def _ago(**kw: float) -> str:
    return (datetime.now(UTC) - timedelta(**kw)).strftime("%Y-%m-%dT%H:%M:%S.123456789Z")


class FakeFly:
    """In-memory Machines API: Machines with states, and an exec that understands the sandbox's commands."""

    def __init__(self) -> None:
        self.machines: dict[str, dict[str, Any]] = {}
        self.files: dict[str, bytes] = {}
        self.calls: list[tuple[str, ...]] = []
        self.created: list[dict[str, Any]] = []
        self.execs: list[dict[str, Any]] = []
        self.next_exec: dict[str, Any] = {"exit_code": 0, "stdout": "hello\n", "stderr": ""}

    def add(self, mid: str, conversation: str, image: str = IMAGE, state: str = "started", updated: str = "") -> None:
        self.machines[mid] = {
            "id": mid,
            "state": state,
            "updated_at": updated or _ago(seconds=1),
            "config": {"image": image, "metadata": {CONVERSATION_KEY: conversation, IMAGE_KEY: image}},
        }

    def list_machines(self, *, conversation_id: str | None = None, states: str | None = None) -> list[dict[str, Any]]:
        out = list(self.machines.values())
        if conversation_id:
            out = [m for m in out if m["config"]["metadata"][CONVERSATION_KEY] == conversation_id]
        if states:
            out = [m for m in out if m["state"] in states.split(",")]
        return out

    def create(self, body: dict[str, Any]) -> dict[str, Any]:
        self.created.append(body)
        mid = f"m{len(self.created)}"
        self.machines[mid] = {"id": mid, "state": "started", "updated_at": _ago(seconds=0), "config": body["config"]}
        return {"id": mid}

    def _need(self, mid: str) -> dict[str, Any]:
        if mid not in self.machines:
            raise FlyApiError(404, "machine not found")
        return self.machines[mid]

    def start(self, mid: str) -> None:
        self.calls.append(("start", mid))
        self._need(mid)["state"] = "started"

    def suspend(self, mid: str) -> None:
        self.calls.append(("suspend", mid))
        self._need(mid)["state"] = "suspended"

    def stop(self, mid: str) -> None:
        self.calls.append(("stop", mid))
        self._need(mid)["state"] = "stopped"

    def wait(self, mid: str, state: str = "started", timeout: int = 60) -> None:
        self.calls.append(("wait", mid, state))

    def destroy(self, mid: str) -> None:
        self.calls.append(("destroy", mid))
        self._need(mid)
        del self.machines[mid]

    def exec(self, mid: str, command: list[str], *, timeout: int, stdin: str | None = None) -> dict[str, Any]:
        if self._need(mid)["state"] != "started":
            raise FlyApiError(412, "machine not running")
        self.execs.append({"machine": mid, "command": command, "timeout": timeout, "stdin": stdin})
        inner = command[command.index("setpriv") :]
        script, path = (inner[-3], inner[-1]) if inner[-5:-3] == ["sh", "-c"] else (None, None)
        if script and "base64 -d" in script:
            self.files[path] = base64.b64decode(stdin or "")
            return {"exit_code": 0, "stdout": "", "stderr": ""}
        if script and "base64 -w0" in script:
            if path == "/workspace":
                return {"exit_code": 3, "stdout": "", "stderr": ""}
            if path not in self.files:
                return {"exit_code": 4, "stdout": "", "stderr": ""}
            return {"exit_code": 0, "stdout": base64.b64encode(self.files[path]).decode(), "stderr": ""}
        return self.next_exec


def sandbox(fake: FakeFly, conversation: str = "conv-1", **kw: Any) -> FlySandbox:
    manager = FlySandboxManager(fly_settings(**kw), api=fake)
    return FlySandbox(manager, conversation, {"ROARR_TOKEN": "ksb_x", "ROARR_PROXY_URL": "http://[fdaa::2]:8000"})


def test_first_command_creates_a_locked_down_machine():
    fake = FakeFly()
    res = sandbox(fake).execute("python3 -c 'print(1)'", timeout=30)
    assert res.output == "hello\n" and res.exit_code == 0

    body = fake.created[0]
    config = body["config"]
    assert body["name"] == "sbx-conv-1" and config["image"] == IMAGE
    assert config["metadata"] == {CONVERSATION_KEY: "conv-1", IMAGE_KEY: IMAGE}
    assert config["guest"] == {"cpu_kind": "shared", "cpus": 1, "memory_mb": 1024}
    assert config["restart"] == {"policy": "no"}
    assert "services" not in config and "env" not in config  # nothing reaches it; no secrets baked in
    assert ("wait", "m1", "started") in fake.calls

    cmd = fake.execs[-1]["command"]
    # As root first: lock Fly's API socket and open the firewall to this backend's address only.
    assert cmd[:2] == ["sh", "-c"] and "chmod go-rwx /.fly" in cmd[2] and "sandbox-allow-proxy" in cmd[2]
    assert cmd[3:6] == ["sh", "fdaa::2", "8000"]
    agent = cmd[cmd.index("setpriv") :]
    assert agent[:5] == ["setpriv", "--reuid=1000", "--regid=1000", "--clear-groups", "--no-new-privs"]
    assert agent[5:9] == ["env", "-i", "-C", "/workspace"]  # clean environment, in /workspace
    assert "ROARR_TOKEN=ksb_x" in agent and "PYTHONPATH=/opt/roarr" in agent
    assert agent[-6:] == ["timeout", "--signal=KILL", "30s", "bash", "-lc", "python3 -c 'print(1)'"]
    assert fake.execs[-1]["timeout"] == 40


def test_output_keeps_stderr_and_reports_timeouts():
    fake = FakeFly()
    fake.next_exec = {"exit_code": 1, "stdout": "partial", "stderr": "Traceback\nValueError: x"}
    res = sandbox(fake).execute("python3 bad.py")
    assert res.exit_code == 1 and res.output == "partial\n[stderr] Traceback\n[stderr] ValueError: x"

    fake.next_exec = {"exit_code": 137, "stdout": "", "stderr": ""}
    res = sandbox(fake).execute("sleep 999", timeout=5)
    assert "longer than 5s" in res.output


def test_suspended_machine_is_woken_and_reused():
    fake = FakeFly()
    fake.add("old", "conv-1", state="suspended")
    res = sandbox(fake).execute("ls")
    assert res.exit_code == 0 and not fake.created
    assert ("start", "old") in fake.calls and fake.execs[-1]["machine"] == "old"


def test_outdated_failed_or_destroyed_machines_are_replaced():
    fake = FakeFly()
    fake.add("stale", "conv-1", image="registry.fly.io/roarr-sandbox:sbx-old")
    fake.add("broken", "conv-1", state="failed")
    sb = sandbox(fake)
    sb.execute("ls")
    assert ("destroy", "stale") in fake.calls and ("destroy", "broken") in fake.calls
    assert list(fake.machines) == ["m1"] and fake.created[0]["config"]["image"] == IMAGE

    del fake.machines["m1"]  # destroyed outside this process
    assert sb.execute("ls").exit_code == 0 and "m2" in fake.machines


def test_files_go_in_and_out_as_base64():
    fake = FakeFly()
    sb = sandbox(fake)
    data = "col\nété\n".encode()
    assert sb.upload_files([("notes/a.csv", data)])[0].error is None
    assert fake.files == {"/workspace/notes/a.csv": data}
    got = sb.download_files(["/workspace/notes/a.csv", "/workspace/missing.csv", "/workspace"])
    assert got[0].content == data and got[0].error is None
    assert got[1].error == "file_not_found" and got[2].error == "is_directory"


def test_unconfigured_sandbox_fails_closed():
    manager = FlySandboxManager(Settings(sandbox_mode="fly", sandbox_fly_api_token="", sandbox_fly_image=""))
    assert manager.problem() == "SANDBOX_FLY_API_TOKEN and SANDBOX_FLY_IMAGE not set"
    res = FlySandbox(manager, "conv-1", {}).execute("ls")
    assert res.exit_code == 1 and res.output.startswith("Sandbox unavailable: SANDBOX_FLY_API_TOKEN")


def test_reaper_suspends_idle_machines_and_destroys_old_ones():
    fake = FakeFly()
    fake.add("busy", "c-busy")
    fake.add("idle", "c-idle", updated=_ago(hours=2))  # unknown to this process: idle since it started
    fake.add("old", "c-old", state="suspended", updated=_ago(days=30))
    fake.add("recent", "c-recent", state="suspended", updated=_ago(days=1))
    manager = FlySandboxManager(fly_settings(), api=fake)
    manager.last_used["c-busy"] = time.monotonic()
    manager.reap()
    assert fake.machines["busy"]["state"] == "started"
    assert fake.machines["idle"]["state"] == "suspended"
    assert "old" not in fake.machines and fake.machines["recent"]["state"] == "suspended"


def test_deleting_a_conversation_destroys_its_machine():
    fake = FakeFly()
    fake.add("m-x", "conv-x")
    FlySandboxManager(fly_settings(), api=fake).remove("conv-x")
    assert "m-x" not in fake.machines


def test_proxy_url_is_this_backend_machines_address(monkeypatch):
    monkeypatch.setenv("FLY_PRIVATE_IP", "fdaa:c3:7d5a:a7b:239:227b:925c:2")
    monkeypatch.setenv("PORT", "8000")
    url = proxy_url(Settings(sandbox_fly_proxy_url=""))
    assert url == "http://[fdaa:c3:7d5a:a7b:239:227b:925c:2]:8000"
    assert _proxy_endpoint(url) == ("fdaa:c3:7d5a:a7b:239:227b:925c:2", "8000")
    assert proxy_url(Settings(sandbox_fly_proxy_url="http://[fdaa::9]:1/")) == "http://[fdaa::9]:1"
    monkeypatch.delenv("FLY_PRIVATE_IP")
    assert proxy_url(Settings(sandbox_fly_proxy_url="")) == ""


@pytest.mark.parametrize(("token", "header"), [("FlyV1 fm2_abc", "FlyV1 fm2_abc"), ("abc", "Bearer abc")])
def test_machines_api_requests(token, header):
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/exec"):
            return httpx.Response(200, json={"exit_code": 0, "stdout": "ok", "stderr": "", "exit_signal": 0})
        if request.method == "GET" and request.url.path.endswith("/machines"):
            return httpx.Response(200, json=[])
        if request.method == "DELETE":
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(404, json={"error": "machine not found"})

    api = FlyMachines("roarr-sandbox", token, transport=httpx.MockTransport(handle))
    assert api.exec("m1", ["ls"], timeout=40, stdin="aGk=")["stdout"] == "ok"
    api.list_machines(conversation_id="conv-1", states="started")
    api.destroy("m1")
    with pytest.raises(FlyApiError) as err:
        api.start("m1")
    assert err.value.status == 404

    exec_req, list_req, delete_req, _ = seen
    assert all(r.headers["Authorization"] == header for r in seen)
    assert str(exec_req.url) == "https://api.machines.dev/v1/apps/roarr-sandbox/machines/m1/exec"
    assert json.loads(exec_req.content) == {"command": ["ls"], "timeout": 40, "stdin": "aGk="}
    assert list_req.url.params[f"metadata.{CONVERSATION_KEY}"] == "conv-1" and list_req.url.params["state"] == "started"
    assert delete_req.url.params["force"] == "true"


def test_sandbox_image_locks_down_the_machine():
    dockerfile = (SANDBOX_DIR / "Dockerfile").read_text()
    # COPY keeps 0600 modes from the checkout; the non-root sandbox user must be able to import roarr.
    assert dockerfile.index("COPY sdk/roarr /opt/roarr/roarr") < dockerfile.index("RUN chmod -R a+rX /opt/roarr")
    assert "iptables" in dockerfile and 'CMD ["/usr/local/bin/sandbox-init"]' in dockerfile
    assert "useradd --create-home --uid 1000 agent" in dockerfile  # SANDBOX_UID in fly_sandbox.py
    assert "chmod 0700 /usr/local/bin/sandbox-init /usr/local/bin/sandbox-allow-proxy" in dockerfile  # root only

    init = (SANDBOX_DIR / "init.sh").read_text()
    assert init.startswith("#!/bin/sh") and "set -eu" in init  # a failed rule stops the Machine
    assert '"$IPT4" -P OUTPUT DROP' in init and '"$IPT6" -P OUTPUT DROP' in init
    # Nothing is let out at boot (no DNS, no private network): only loopback, replies, IPv6 neighbor
    # discovery (to reach the gateway at all), and the chain.
    assert [line.strip() for line in init.splitlines() if "-j ACCEPT" in line] == [
        '"$ipt" -A OUTPUT -o lo -j ACCEPT',
        '"$ipt" -A OUTPUT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT',
        '"$IPT6" -A OUTPUT -p ipv6-icmp --icmpv6-type neighbour-solicitation -j ACCEPT',
        '"$IPT6" -A OUTPUT -p ipv6-icmp --icmpv6-type neighbour-advertisement -j ACCEPT',
    ]
    assert '"$IPT6" -A OUTPUT -j ROARR_PROXY' in init
    assert init.rstrip().endswith("exec sleep infinity")

    allow = (SANDBOX_DIR / "allow-proxy.sh").read_text()
    assert "set -eu" in allow and "*[!0-9a-fA-F:]*" in allow and "*[!0-9]*" in allow  # an address, not a range
    rules = [line for line in allow.splitlines() if line.startswith('"$ipt"')]
    assert rules == ['"$ipt" -F ROARR_PROXY', '"$ipt" -A ROARR_PROXY -d "$addr" -p tcp --dport "$port" -j ACCEPT']
