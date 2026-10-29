import asyncio
import json
import socket
import textwrap
import uuid
from typing import Any

import pytest
import uvicorn
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from app.agent.factory import build_agent
from app.config import get_settings
from app.integrations.errors import PlatformError
from app.integrations.meta import client as meta_client
from app.integrations.shopify import client as shopify_client
from app.main import app
from app.runtime import get_runtime
from app.sandbox.docker_sandbox import DockerManager, DockerSandbox
from app.services import sandbox_tokens
from tests.conftest import read_events, signup

TOKEN = "shpat_0123456789abcdef0123456789abcdef"
META_TOKEN = "EAAB" + "z" * 60


# ---- pure units ---------------------------------------------------------------------


def test_mutation_detection():
    assert shopify_client.is_mutation('mutation { productDelete(input: {id: "1"}) { deletedProductId } }')
    assert not shopify_client.is_mutation("{ shop { name } }")
    assert shopify_client.is_mutation("query A { shop { name } } mutation B { x }")
    with pytest.raises(PlatformError) as e:
        shopify_client.is_mutation("{ shop { name ")
    assert e.value.code == "invalid_query"


def test_meta_path_rules_and_redaction():
    assert meta_client.normalize_path("/v24.0/act_1/insights") == "act_1/insights"
    for bad in ("https://evil.com/x", "act_1/../me", "oauth/access_token", "act_1/insights?fields=x"):
        with pytest.raises(PlatformError):
            meta_client.normalize_path(bad)
    body = {
        "data": [{"note": f"tok {META_TOKEN}"}],
        "paging": {
            "cursors": {"after": "C"},
            "next": f"https://graph.facebook.com/v24.0/act_1/ads?access_token={META_TOKEN}&after=C",
        },
    }
    clean = json.dumps(meta_client.redact(body, META_TOKEN))
    assert META_TOKEN not in clean and '"after": "C"' in clean


async def test_sandbox_tokens(client):
    redis = get_runtime().redis
    ws, run = uuid.uuid4(), uuid.uuid4()
    token = await sandbox_tokens.mint(redis, workspace_id=ws, run_id=run)
    assert (await sandbox_tokens.resolve(redis, token)).workspace_id == ws
    await sandbox_tokens.revoke(redis, token)
    assert await sandbox_tokens.resolve(redis, token) is None


# ---- proxy ----------------------------------------------------------------------------


async def _workspace_with_shopify(client) -> str:
    ws = (await signup(client))["workspaces"][0]["id"]
    r = await client.put(
        f"/api/workspaces/{ws}/connectors/shopify", json={"shop_domain": "demo.myshopify.com", "access_token": TOKEN}
    )
    assert r.status_code == 200
    return ws


async def test_proxy_rules(client, monkeypatch):
    ws = await _workspace_with_shopify(client)
    calls: list[dict[str, Any]] = []

    async def fake_graphql(**kw):
        calls.append(kw)
        return {"data": {"shop": {"name": "Demo"}}}

    monkeypatch.setattr(shopify_client, "graphql", fake_graphql)
    url = "/api/sandbox/v1/shopify/graphql"
    assert (await client.post(url, json={"query": "{ shop { name } }"})).status_code == 401

    token = await sandbox_tokens.mint(get_runtime().redis, workspace_id=uuid.UUID(ws), run_id=uuid.uuid4())
    auth = {"Authorization": f"Bearer {token}"}
    ok = await client.post(url, json={"query": "{ shop { name } }"}, headers=auth)
    assert ok.status_code == 200 and ok.json()["data"]["data"]["shop"]["name"] == "Demo"
    assert calls[0]["access_token"] == TOKEN and calls[0]["shop_domain"] == "demo.myshopify.com"

    write = await client.post(
        url, json={"query": 'mutation { productDelete(input:{id:"1"}) { deletedProductId } }'}, headers=auth
    )
    assert write.status_code == 403 and write.json()["detail"]["code"] == "write_requires_approval"
    assert "shopify_write" in write.json()["detail"]["message"]
    assert len(calls) == 1  # the mutation never reached Shopify

    meta_post = await client.post(
        "/api/sandbox/v1/meta", json={"method": "POST", "path": "123", "params": {}}, headers=auth
    )
    assert meta_post.status_code == 403
    meta_get = await client.post("/api/sandbox/v1/meta", json={"path": "act_1/campaigns"}, headers=auth)
    assert meta_get.status_code == 409 and meta_get.json()["detail"]["code"] == "not_connected"


# ---- docker sandbox (mocked docker API) ------------------------------------------------


class _ExecResult:
    def __init__(self, code: int, out: bytes) -> None:
        self.exit_code, self.output = code, out


class FakeContainer:
    def __init__(self, labels: dict[str, str] | None = None) -> None:
        self.status, self.execs, self.labels, self.removed = "running", [], labels or {}, False

    def remove(self, force: bool = False) -> None:
        self.removed = True

    def exec_run(self, cmd, **kw):  # type: ignore[no-untyped-def]
        self.execs.append((cmd, kw))
        return _ExecResult(0, b"hello\n")

    def reload(self) -> None: ...
    def start(self) -> None:
        self.status = "running"


class FakeDocker:
    def __init__(self) -> None:
        from docker.errors import NotFound

        self.NotFound, self.created, self.container = NotFound, None, FakeContainer()
        outer = self

        class Containers:
            def get(self, name):  # type: ignore[no-untyped-def]
                if outer.created is None:
                    raise outer.NotFound("no")
                return outer.container

            def run(self, image, **kw):  # type: ignore[no-untyped-def]
                outer.created = {"image": image, **kw}
                outer.container = FakeContainer(kw.get("labels"))
                return outer.container

        class Images:
            def get(self, name): ...  # type: ignore[no-untyped-def]

        class Networks:
            def get(self, name): ...  # type: ignore[no-untyped-def]

        self.containers, self.images, self.networks = Containers(), Images(), Networks()


def test_docker_sandbox_is_locked_down():
    fake = FakeDocker()
    manager = DockerManager(get_settings(), client=fake)
    sb = DockerSandbox(manager, "conv-1", {"KLUCK_TOKEN": "ksb_x", "KLUCK_PROXY_URL": "http://sandbox-gateway:8080"})
    res = sb.execute("python3 -c 'print(1)'", timeout=30)
    assert res.output == "hello\n" and res.exit_code == 0
    c = fake.created
    assert c["image"] == manager.image and c["image"].startswith("kluck-sandbox:") and len(c["image"]) == 26
    assert c["labels"]["kluck.image"] == manager.image
    assert c["name"] == "kluck-sbx-conv-1" and c["network"] == "kluck-sandbox"
    assert c["user"] == "agent" and c["cap_drop"] == ["ALL"] and c["security_opt"] == ["no-new-privileges"]
    assert c["pids_limit"] == 256 and c["mem_limit"] == "1g" and "environment" not in c  # no secrets baked in
    cmd, kw = fake.container.execs[-1]
    assert cmd[:4] == ["timeout", "--signal=KILL", "30s", "bash"]
    assert kw["environment"]["KLUCK_TOKEN"] == "ksb_x" and kw["user"] == "agent"


# ---- end to end: agent runs Python in the sandbox against the proxy ----------------------

SCRIPT: dict[str, Any] = {}


def _is_preview(m) -> bool:  # type: ignore[no-untyped-def]
    """The image previews PreviewMiddleware adds after tool results aren't a new user turn."""
    return isinstance(m.content, list) and "[Previews" in str(m.content[0])


class ExecModel(BaseChatModel):
    """Calls one tool (SCRIPT['call']) then answers with the tool's output. Records bound tool names."""

    @property
    def _llm_type(self) -> str:
        return "exec-test"

    def bind_tools(self, tools, **kw):  # type: ignore[no-untyped-def]
        names = [getattr(t, "name", None) or t.get("name") for t in tools]
        return self.bind(bound_tools=names)

    def _generate(self, messages, stop=None, run_manager=None, bound_tools=None, **kw):  # type: ignore[no-untyped-def]
        humans = [m for m in messages if m.type == "human"]
        system = str(messages[0].content) if messages and messages[0].type == "system" else ""
        if humans and str(humans[0].content).startswith("SUB:"):  # running as a subagent
            SCRIPT.setdefault("sub_bound", []).append(bound_tools or [])
            SCRIPT.setdefault("sub_system", []).append(system)
            return ChatResult(generations=[ChatGeneration(message=AIMessage(content="sub done"))])
        SCRIPT.setdefault("bound", []).append(bound_tools or [])
        SCRIPT.setdefault("system", []).append(system)
        SCRIPT.setdefault("calls", []).append(list(messages))
        last_human = max(i for i, m in enumerate(messages) if m.type == "human" and not _is_preview(m))
        tool_msgs = [m for m in messages[last_human:] if m.type == "tool"]
        if not tool_msgs:
            msg = AIMessage(content="", tool_calls=[{**SCRIPT["call"], "id": f"call_{len(SCRIPT['bound'])}"}])
        else:
            msg = AIMessage(content=f"RESULT: {tool_msgs[-1].content}")
        return ChatResult(generations=[ChatGeneration(message=msg)])


@pytest.fixture
async def live_proxy(client):
    """Serve the app over real HTTP so code in the sandbox can call the data proxy."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, lifespan="off", log_level="warning"))
    task = asyncio.create_task(server.serve())
    while not server.started:  # noqa: ASYNC110 - uvicorn exposes no startup event
        await asyncio.sleep(0.02)
    settings = get_settings()
    old = settings.sandbox_proxy_url
    settings.sandbox_proxy_url = f"http://127.0.0.1:{port}"
    rt = get_runtime()
    rt.agents.override = build_agent(
        checkpointer=rt.checkpointer, store=rt.store, model=ExecModel(), sandbox=rt.agents.sandbox
    )
    SCRIPT.clear()
    yield
    rt.agents.override = None
    settings.sandbox_proxy_url = old
    server.should_exit = True
    await task


async def _run(client, ws: str, text: str) -> list[dict[str, Any]]:
    conv = (await client.post(f"/api/workspaces/{ws}/conversations", json={})).json()["id"]
    r = await client.post(f"/api/workspaces/{ws}/conversations/{conv}/messages", json={"content": text})
    return await read_events(client, r.json()["run"]["id"])


async def test_agent_reads_shopify_from_sandbox_code(client, live_proxy, monkeypatch):
    async def fake_graphql(**kw):
        return {"data": {"shop": {"name": "Demo Store", "currencyCode": "AED"}}}

    monkeypatch.setattr(shopify_client, "graphql", fake_graphql)
    ws = await _workspace_with_shopify(client)
    code = textwrap.dedent("""
        python3 - <<'PY'
        import os
        from kluck import shopify, WriteNeedsApproval
        print("SHOP", shopify.query("{ shop { name currencyCode } }")["shop"]["name"])
        try:
            shopify.query('mutation { productDelete(input: {id: "1"}) { deletedProductId } }')
        except WriteNeedsApproval as e:
            print("BLOCKED", e.code)
        print("HAS_SHOPIFY_TOKEN", "shpat_" in str(os.environ))
        PY
    """).strip()
    SCRIPT["call"] = {"name": "execute", "args": {"command": code}}
    redis = get_runtime().redis
    tokens_before = {k async for k in redis.scan_iter("kluck:sbx-token:*")}
    events = await _run(client, ws, "what's my store called?")
    assert events[-1]["status"] == "completed", events[-3:]
    out = next(e for e in events if e["type"] == "tool.result")["output"]
    assert "SHOP Demo Store" in out
    assert "BLOCKED write_requires_approval" in out
    assert "HAS_SHOPIFY_TOKEN False" in out
    # Write tools are offered because Shopify is connected; meta_write isn't (Meta not connected).
    assert "shopify_write" in SCRIPT["bound"][0] and "meta_write" not in SCRIPT["bound"][0]
    assert "execute" in SCRIPT["bound"][0]

    # The run's token is revoked when the run ends.
    assert {k async for k in redis.scan_iter("kluck:sbx-token:*")} == tokens_before


async def test_shopify_write_needs_approval(client, live_proxy, monkeypatch):
    sent: list[str] = []

    async def fake_graphql(**kw):
        sent.append(kw["query"])
        return {"data": {"productUpdate": {"product": {"id": "gid://shopify/Product/1"}, "userErrors": []}}}

    monkeypatch.setattr(shopify_client, "graphql", fake_graphql)
    ws = await _workspace_with_shopify(client)
    mutation = 'mutation { productUpdate(product: {id: "gid://shopify/Product/1", title: "New"}) { product { id } } }'
    args = {
        "mutation": mutation,
        "summary": "Rename the hero product",
        "reason": "The new name matches what customers search for.",
        "changes": [{"item": "Product 'Old'", "field": "Title", "before": "Old", "after": "New"}],
    }
    SCRIPT["call"] = {"name": "shopify_write", "args": args}
    events = await _run(client, ws, "rename it")
    assert events[-1]["status"] == "interrupted" and not sent
    req = next(e for e in events if e["type"] == "approval.required")
    shown = req["action_requests"][0]["args"]
    assert shown["summary"] == "Rename the hero product" and shown["changes"][0]["after"] == "New"

    r = await client.post(f"/api/approvals/{req['approval_id']}/decide", json={"decisions": [{"type": "approve"}]})
    resumed = await read_events(client, r.json()["run"]["id"])
    assert resumed[-1]["status"] == "completed" and sent == [mutation]
    assert '"ok": true' in next(e for e in resumed if e["type"] == "tool.result")["output"]


async def test_subagents_never_get_write_tools(client, live_proxy):
    ws = await _workspace_with_shopify(client)
    SCRIPT["call"] = {"name": "task", "args": {"subagent_type": "general-purpose", "description": "SUB: analyse"}}
    events = await _run(client, ws, "delegate")
    assert events[-1]["status"] == "completed"
    assert "shopify_write" in SCRIPT["bound"][0]
    sub = SCRIPT["sub_bound"][0]
    assert "execute" in sub and "shopify_write" not in sub and "meta_write" not in sub


def test_outdated_sandbox_container_is_recreated():
    fake = FakeDocker()
    manager = DockerManager(get_settings(), client=fake)
    old = FakeContainer({"kluck.image": "kluck-sandbox:000000000000"})
    fake.created, fake.container = {"image": "old"}, old
    container = manager.container_for("conv-2")
    assert old.removed and container is not old
    assert fake.created["image"] == manager.image


def test_image_tag_tracks_sandbox_folder(tmp_path):
    from app.sandbox.docker_sandbox import build_context_hash

    (tmp_path / "Dockerfile").write_text("FROM python:3.12-slim\n")
    (tmp_path / "sdk").mkdir()
    (tmp_path / "sdk" / "x.py").write_text("a = 1\n")
    before = build_context_hash(tmp_path)
    (tmp_path / "sdk" / "x.py").write_text("a = 2\n")
    assert build_context_hash(tmp_path) != before


def test_sandbox_image_makes_sdk_readable():
    """Regression: COPY keeps 0600 modes from the checkout; the non-root sandbox user couldn't import kluck."""
    from app.sandbox.docker_sandbox import BUILD_CONTEXT

    dockerfile = (BUILD_CONTEXT / "Dockerfile").read_text()
    assert dockerfile.index("COPY sdk/kluck /opt/kluck/kluck") < dockerfile.index("RUN chmod -R a+rX /opt/kluck")
    assert dockerfile.index("RUN chmod -R a+rX /opt/kluck") < dockerfile.index("USER agent")
