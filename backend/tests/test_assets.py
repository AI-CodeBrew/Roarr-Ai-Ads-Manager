import pytest

from app.agent.factory import build_agent
from app.agent.workspace_context import format_assets
from app.runtime import get_runtime
from app.tools import read_tools
from tests.conftest import read_events, signup
from tests.test_sandbox import SCRIPT, ExecModel

DOC = "# Launch plan\n\n## Budget\n$1,500 / week\n\n## Creatives\n- Hero shot\n"


@pytest.fixture
async def doc_agent(client, monkeypatch, tmp_path):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "media_dir", str(tmp_path))
    rt = get_runtime()
    rt.agents.override = build_agent(
        checkpointer=rt.checkpointer, store=rt.store, model=ExecModel(), sandbox=rt.agents.sandbox
    )
    SCRIPT.clear()
    yield
    rt.agents.override = None


async def _call(client, ws: str, conv: str, name: str, args: dict) -> list[dict]:
    SCRIPT.clear()
    SCRIPT["call"] = {"name": name, "args": args}
    run = (await client.post(f"/api/workspaces/{ws}/conversations/{conv}/messages", json={"content": "go"})).json()[
        "run"
    ]["id"]
    return await read_events(client, run)


def _result(events: list[dict]) -> str:
    return next(e for e in events if e["type"] == "tool.result")["output"]


def test_document_tools_always_offered():
    names = [t.name for t in read_tools()]
    assert {"create_document", "update_document", "read_document"} <= set(names)


def test_format_assets():
    assert format_assets([]) == ""
    text = format_assets(
        [
            {"id": "a1", "kind": "document", "title": "Plan", "version": 3},
            {"id": "a2", "kind": "image", "title": "Hero", "version": 1},
        ]
    )
    assert '- Document "Plan" (asset id a1, version 3)' in text and '- Image "Hero" (asset id a2)' in text


async def test_documents_create_update_read(client, doc_agent):
    ws = (await signup(client))["workspaces"][0]["id"]
    conv = (await client.post(f"/api/workspaces/{ws}/conversations", json={})).json()["id"]

    events = await _call(client, ws, conv, "create_document", {"title": "Serum  launch plan", "content": DOC})
    asset = next(e for e in events if e["type"] == "asset.created")["asset"]
    assert asset["kind"] == "document" and asset["title"] == "Serum launch plan" and asset["version"] == 1
    assert asset["filename"] == "serum-launch-plan.md" and asset["content_type"] == "text/markdown"
    assert "asset panel" in _result(events)
    assert (await client.get(asset["url"])).text == DOC

    # Targeted edit: in place. Same asset and version, new file; the old file is gone.
    edit = {"old_text": "$1,500 / week", "new_text": "$2,000 / week"}
    events = await _call(client, ws, conv, "update_document", {"asset_id": asset["id"], "edits": [edit]})
    edited = next(e for e in events if e["type"] == "asset.updated")["asset"]
    assert edited["id"] == asset["id"] and edited["version"] == 1 and edited["file_id"] != asset["file_id"]
    assert "$2,000 / week" in (await client.get(edited["url"])).text
    assert (await client.get(asset["url"])).status_code == 404

    # An edit that doesn't match changes nothing.
    events = await _call(
        client, ws, conv, "update_document", {"asset_id": asset["id"], "edits": [{"old_text": "nope", "new_text": "x"}]}
    )
    assert "isn't in the document" in _result(events) and not any(e["type"] == "asset.updated" for e in events)
    events = await _call(client, ws, conv, "update_document", {"asset_id": asset["id"]})
    assert "either `edits` or `content`" in _result(events)

    # Full rewrite with a new title: still one document, one version.
    events = await _call(
        client, ws, conv, "update_document", {"asset_id": asset["id"], "content": "# New plan\n", "title": "Plan v2"}
    )
    rewritten = next(e for e in events if e["type"] == "asset.updated")["asset"]
    assert rewritten["version"] == 1 and rewritten["title"] == "Plan v2"

    events = await _call(client, ws, conv, "read_document", {"asset_id": asset["id"]})
    assert "# New plan" in _result(events)

    detail = (await client.get(f"/api/workspaces/{ws}/conversations/{conv}")).json()
    assert len(detail["assets"]) == 1
    a = detail["assets"][0]
    assert a["title"] == "Plan v2" and a["current_version"] == 1 and len(a["versions"]) == 1
    assert a["versions"][0]["file_id"] == rewritten["file_id"]
    asset_parts = [p for m in detail["messages"] for p in m["parts"] if p["type"] == "asset"]
    assert [(p["asset"]["version"], p["created"]) for p in asset_parts] == [(1, True), (1, False), (1, False)]


async def test_documents_are_workspace_scoped(client, doc_agent):
    ws = (await signup(client))["workspaces"][0]["id"]
    conv = (await client.post(f"/api/workspaces/{ws}/conversations", json={})).json()["id"]
    events = await _call(client, ws, conv, "create_document", {"title": "Secret", "content": "# hi"})
    asset = next(e for e in events if e["type"] == "asset.created")["asset"]

    await client.post("/api/auth/logout")
    ws2 = (await signup(client, email="other@store.com", name="Omar"))["workspaces"][0]["id"]
    conv2 = (await client.post(f"/api/workspaces/{ws2}/conversations", json={})).json()["id"]
    assert (await client.get(asset["url"])).status_code == 404
    events = await _call(client, ws2, conv2, "read_document", {"asset_id": asset["id"]})
    assert "No document" in _result(events)
