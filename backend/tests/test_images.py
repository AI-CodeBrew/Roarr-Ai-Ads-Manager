import base64
from types import SimpleNamespace
from typing import Any

import pytest

from app.agent.factory import build_agent
from app.config import get_settings
from app.runtime import get_runtime
from app.tools import all_tools, image_director_tools, images, read_tools
from tests.conftest import read_events, signup
from tests.test_sandbox import SCRIPT, ExecModel

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)
CALLS: list[dict[str, Any]] = []


async def fake_openai(**kw):  # type: ignore[no-untyped-def]
    CALLS.append(kw)
    return SimpleNamespace(
        data=[SimpleNamespace(b64_json=base64.b64encode(PNG).decode()) for _ in range(kw["n"])],
        usage={
            "input_tokens": 100,
            "output_tokens": 4000,
            "input_tokens_details": {"text_tokens": 100, "image_tokens": 0},
        },
    )


def test_image_cost():
    usage = {
        "input_tokens": 1100,
        "output_tokens": 4000,
        "input_tokens_details": {"text_tokens": 100, "image_tokens": 1000},
    }
    assert images.image_cost(usage) == pytest.approx((100 * 5 + 1000 * 8 + 4000 * 30) / 1e6)
    assert images.image_cost(None) == 0


def test_offered_only_with_openai_key(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "openai_api_key", None)
    assert image_director_tools() == []
    assert "render_image_plan" not in [t.name for t in all_tools()]
    monkeypatch.setattr(s, "openai_api_key", "sk-test")
    creative = [t.name for t in image_director_tools()]
    assert {"generate_image", "save_image_plan", "get_image_plan", "view_image"} <= set(creative)
    assert "render_image_plan" not in creative  # rendering a plan waits for the merchant; the main agent does it
    main = [t.name for t in all_tools()]
    assert {"render_image_plan", "get_image_plan"} <= set(main) and "generate_image" not in main
    assert "generate_image" not in [t.name for t in read_tools()]  # general-purpose helpers don't make images


@pytest.fixture
async def image_agent(client, monkeypatch, tmp_path):
    s = get_settings()
    monkeypatch.setattr(s, "openai_api_key", "sk-test")
    monkeypatch.setattr(s, "media_dir", str(tmp_path))
    monkeypatch.setattr(images, "call_openai", fake_openai)
    CALLS.clear()
    rt = get_runtime()
    rt.agents.override = build_agent(
        checkpointer=rt.checkpointer,
        store=rt.store,
        model=ExecModel(),
        sandbox=rt.agents.sandbox,
        extra_tools=image_director_tools(),
    )
    SCRIPT.clear()
    yield
    rt.agents.override = None


async def _run(client, ws: str, args: dict, conv: str | None = None) -> list[dict]:
    SCRIPT.clear()
    SCRIPT["call"] = {"name": "generate_image", "args": args}
    conv = conv or (await client.post(f"/api/workspaces/{ws}/conversations", json={})).json()["id"]
    run = (
        await client.post(f"/api/workspaces/{ws}/conversations/{conv}/messages", json={"content": "make an image"})
    ).json()["run"]["id"]
    return await read_events(client, run)


async def test_images_are_assets_and_revisions_are_versions(client, image_agent):
    ws = (await signup(client))["workspaces"][0]["id"]
    conv = (await client.post(f"/api/workspaces/{ws}/conversations", json={})).json()["id"]
    events = await _run(
        client,
        ws,
        {
            "prompt": "Serum bottle on marble, soft light",
            "n": 2,
            "size": "1024x1536",
            "quality": "high",
            "title": "Serum hero",
        },
        conv,
    )
    assert events[-1]["status"] == "completed"
    created = [e["asset"] for e in events if e["type"] == "asset.created"]
    assert [a["title"] for a in created] == ["Serum hero (1)", "Serum hero (2)"]
    assert all(a["kind"] == "image" and a["version"] == 1 and a["content_type"] == "image/png" for a in created)
    out = next(e for e in events if e["type"] == "tool.result")["output"]
    assert "![" not in out and "/api/files/" not in out and created[0]["id"] in out  # never inline in the chat
    assert CALLS[0]["size"] == "1024x1536" and CALLS[0]["quality"] == "high" and not CALLS[0]["references"]
    usage = [e for e in events if e["type"] == "usage"][-1]
    assert usage["tool_cost_usd"] == pytest.approx((100 * 5 + 4000 * 30) / 1e6)

    r = await client.get(created[0]["url"])
    assert r.status_code == 200 and r.content == PNG and r.headers["content-type"] == "image/png"

    detail = (await client.get(f"/api/workspaces/{ws}/conversations/{conv}")).json()
    assert [a["title"] for a in detail["assets"]] == ["Serum hero (1)", "Serum hero (2)"]
    parts = detail["messages"][-1]["parts"]
    assert [p["asset"]["id"] for p in parts if p["type"] == "asset"] == [a["id"] for a in created]

    # Revise one: a new version of the same asset, using its current version as the reference.
    events = await _run(client, ws, {"prompt": "Same bottle, but on sand", "asset_id": created[0]["id"]}, conv)
    assert events[-1]["status"] == "completed"
    assert CALLS[-1]["references"][0][1] == PNG and CALLS[-1]["n"] == 1
    updated = next(e["asset"] for e in events if e["type"] == "asset.updated")
    assert updated["id"] == created[0]["id"] and updated["version"] == 2
    detail = (await client.get(f"/api/workspaces/{ws}/conversations/{conv}")).json()
    first = detail["assets"][0]
    assert first["current_version"] == 2 and [v["version"] for v in first["versions"]] == [1, 2]
    assert first["versions"][1]["prompt"] == "Same bottle, but on sand"

    # A new image can use an existing one as a reference.
    events = await _run(client, ws, {"prompt": "Lifestyle scene", "style_images": [created[1]["id"]]}, conv)
    assert events[-1]["status"] == "completed" and CALLS[-1]["references"][0][1] == PNG

    # Other workspaces can't see it.
    await client.post("/api/auth/logout")
    await signup(client, email="other@store.com", name="Omar")
    assert (await client.get(created[0]["url"])).status_code == 404


async def test_bad_reference(client, image_agent):
    ws = (await signup(client))["workspaces"][0]["id"]
    events = await _run(client, ws, {"prompt": "x", "product_images": ["not a url"]})
    assert "Couldn't use a reference image" in next(e for e in events if e["type"] == "tool.result")["output"]
    assert not CALLS


async def test_call_openai_payload(monkeypatch):
    sent: list[tuple[str, dict]] = []

    class FakeImages:
        async def generate(self, **kw):
            sent.append(("generate", kw))

        async def edit(self, **kw):
            sent.append(("edit", kw))

    class FakeClient:
        def __init__(self, **kw):
            self.images = FakeImages()

    import openai

    monkeypatch.setattr(openai, "AsyncOpenAI", FakeClient)
    s = get_settings()
    assert s.image_model == "gpt-image-2.5-flare"
    args = {"prompt": "p", "size": "auto", "quality": "max", "background": "auto", "n": 1}
    await images.call_openai(**args, references=[])
    await images.call_openai(**args, references=[("ref.png", PNG, "image/png")])
    assert sent[0][0] == "generate" and sent[0][1]["model"] == "gpt-image-2.5-flare"
    assert sent[1][0] == "edit" and "input_fidelity" not in sent[1][1]  # rejected by gpt-image-2+
    monkeypatch.setattr(s, "image_model", "gpt-image-1.5")
    await images.call_openai(**args, references=[("ref.png", PNG, "image/png")])
    assert sent[2][1]["input_fidelity"] == "high"
