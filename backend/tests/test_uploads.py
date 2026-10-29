"""Attaching images and videos to a message: upload, send, what the agent is told and shown, and the
tools that take an attached file."""

import io
from typing import Any

import pytest
from langchain_core.messages import HumanMessage
from PIL import Image

from app.agent.factory import build_agent
from app.config import get_settings
from app.runtime import get_runtime
from app.services import uploads
from app.tools import images, video_director_tools
from tests.conftest import read_events, signup
from tests.test_creative import CALLS as IMAGE_CALLS
from tests.test_creative import fake_openai
from tests.test_sandbox import SCRIPT, ExecModel
from tests.test_videos import clip


def jpeg(w: int = 640, h: int = 800, color: tuple[int, int, int] = (190, 120, 90)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (w, h), color).save(out, "JPEG")
    return out.getvalue()


async def upload(client, ws: str, data: bytes, content_type: str, filename: str) -> Any:
    return await client.post(
        f"/api/workspaces/{ws}/uploads?filename={filename}", content=data, headers={"Content-Type": content_type}
    )


@pytest.fixture
async def vision_agent(client, monkeypatch, tmp_path):
    """The main agent on a vision model (scripted with ExecModel), with the directors' tools."""
    s = get_settings()
    monkeypatch.setattr(s, "media_dir", str(tmp_path))
    monkeypatch.setattr(s, "gemini_api_key", "g-test")
    monkeypatch.setattr(s, "openai_api_key", "sk-test")
    monkeypatch.setattr(images, "call_openai", fake_openai)
    rt = get_runtime()
    rt.agents.override = build_agent(
        checkpointer=rt.checkpointer,
        store=rt.store,
        model=ExecModel(),
        sandbox=rt.agents.sandbox,
        model_id="openai:gpt-6-luna",
        extra_tools=[*video_director_tools(), images.generate_image],
    )
    SCRIPT.clear()
    IMAGE_CALLS.clear()
    yield
    rt.agents.override = None


async def test_upload_checks_and_describes_files(client, monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "media_dir", str(tmp_path))
    ws = (await signup(client))["workspaces"][0]["id"]

    r = await upload(client, ws, jpeg(), "image/jpeg", "my%20shirt.jpg")
    assert r.status_code == 201, r.text
    img = r.json()
    assert img["kind"] == "image" and img["filename"] == "my shirt.jpg" and (img["width"], img["height"]) == (640, 800)
    assert (await client.get(img["url"])).content == jpeg()

    r = await upload(client, ws, clip(3), "video/mp4", "reel.mp4")
    assert r.status_code == 201, r.text
    vid = r.json()
    assert vid["kind"] == "video" and vid["duration"] == pytest.approx(3, abs=0.2)
    assert len(vid["frame_ids"]) == uploads.VIDEO_FRAMES and vid["poster_url"].endswith(vid["frame_ids"][0])
    poster = await client.get(vid["poster_url"])
    assert poster.status_code == 200 and poster.headers["content-type"] == "image/jpeg"

    r = await upload(client, ws, b"%PDF-1.4", "application/pdf", "deck.pdf")
    assert r.status_code == 422 and "Attach an image" in r.json()["detail"]
    r = await upload(client, ws, b"xx", "image/heic", "IMG_0001.HEIC")
    assert r.status_code == 422 and "HEIC" in r.json()["detail"]
    r = await upload(client, ws, b"not really a jpeg", "image/jpeg", "broken.jpg")
    assert r.status_code == 422 and "couldn't be read" in r.json()["detail"]
    r = await upload(client, ws, b"not really a video", "video/mp4", "broken.mp4")
    assert r.status_code == 422 and "couldn't be read" in r.json()["detail"]
    monkeypatch.setattr(uploads, "MAX_IMAGE_BYTES", 100)
    r = await upload(client, ws, jpeg(), "image/jpeg", "big.jpg")
    assert r.status_code == 422 and "up to" in r.json()["detail"]


def test_note_for_the_agent():
    note = uploads.describe_for_agent(
        [
            {"kind": "image", "filename": "a.jpg", "file_id": "f1", "width": 10, "height": 20},
            {"kind": "video", "filename": "b.mp4", "file_id": "f2", "duration": 14.24},
            {"kind": "image", "filename": "c.png", "file_id": "f3"},
        ]
    )
    assert note.startswith("[The merchant attached 3 files to this message:")
    assert '- Image 1: "a.jpg", 10x20 (file id f1)' in note and '- Video 1: "b.mp4", 14 s (file id f2)' in note
    assert '- Image 2: "c.png" (file id f3)' in note and "view_image / view_video" in note
    assert uploads.describe_for_agent([]) == ""


async def test_send_with_attachments_and_the_agent_sees_them(client, vision_agent):
    ws = (await signup(client))["workspaces"][0]["id"]
    img = (await upload(client, ws, jpeg(), "image/jpeg", "shirt.jpg")).json()
    vid = (await upload(client, ws, clip(3), "video/mp4", "ref.mp4")).json()
    conv = (await client.post(f"/api/workspaces/{ws}/conversations", json={})).json()["id"]

    # Nothing to send: no text, no files.
    r = await client.post(f"/api/workspaces/{ws}/conversations/{conv}/messages", json={"content": "  "})
    assert r.status_code == 422

    SCRIPT["call"] = {"name": "write_todos", "args": {"todos": []}}
    r = await client.post(
        f"/api/workspaces/{ws}/conversations/{conv}/messages",
        json={"content": "", "attachments": [img["file_id"], vid["file_id"]]},
    )
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["conversation"]["title"] == "Shared files"
    parts = body["message"]["parts"]
    assert [p["type"] for p in parts] == ["attachment", "attachment"] and parts[1]["poster_url"]
    assert (await read_events(client, body["run"]["id"]))[-1]["status"] == "completed"

    # The model got the note (file ids) on the merchant's message, then the pictures right after it.
    first_call = SCRIPT["calls"][0]
    merchant = next(m for m in first_call if isinstance(m, HumanMessage) and "merchant attached" in str(m.content))
    assert img["file_id"] in merchant.content and vid["file_id"] in merchant.content
    shown = first_call[first_call.index(merchant) + 1]
    assert isinstance(shown, HumanMessage) and "[What the merchant attached" in shown.content[0]["text"]
    pictures = [b for b in shown.content if b.get("type") == "image"]
    assert len(pictures) == 1 + uploads.VIDEO_FRAMES  # the image, then the video's frames
    assert any("frame 1 of 4" == b.get("text") for b in shown.content)

    # Stored with the conversation: the parts come back on reload; the pictures aren't in the state.
    detail = (await client.get(f"/api/workspaces/{ws}/conversations/{conv}")).json()
    assert [p["file_id"] for p in detail["messages"][0]["parts"]] == [img["file_id"], vid["file_id"]]
    state = await get_runtime().agents.override.aget_state({"configurable": {"thread_id": conv}})
    assert not any("[What the merchant attached" in str(m.content) for m in state.values["messages"])

    # Next turn without files: nothing extra shown.
    SCRIPT.clear()
    SCRIPT["call"] = {"name": "write_todos", "args": {"todos": []}}
    r = await client.post(f"/api/workspaces/{ws}/conversations/{conv}/messages", json={"content": "thanks"})
    await read_events(client, r.json()["run"]["id"])
    assert not any("[What the merchant attached" in str(m.content) for m in SCRIPT["calls"][0])


async def test_attachments_must_be_this_workspaces_uploads(client, vision_agent):
    ws = (await signup(client))["workspaces"][0]["id"]
    img = (await upload(client, ws, jpeg(), "image/jpeg", "a.jpg")).json()
    await client.post("/api/auth/logout")
    other = (await signup(client, email="omar@store.com", name="Omar"))["workspaces"][0]["id"]
    conv = (await client.post(f"/api/workspaces/{other}/conversations", json={})).json()["id"]
    r = await client.post(
        f"/api/workspaces/{other}/conversations/{conv}/messages",
        json={"content": "use this", "attachments": [img["file_id"]]},
    )
    assert r.status_code == 422 and "attach it again" in r.json()["detail"]
    assert (await client.get(img["url"])).status_code == 404  # and Omar can't open it


async def test_tools_take_attached_files(client, vision_agent):
    ws = (await signup(client))["workspaces"][0]["id"]
    img = (await upload(client, ws, jpeg(), "image/jpeg", "photo.jpg")).json()
    vid = (await upload(client, ws, clip(4), "video/mp4", "ref.mp4")).json()

    async def run(name: str, args: dict) -> list[dict]:
        SCRIPT.clear()
        SCRIPT["call"] = {"name": name, "args": args}
        conv = (await client.post(f"/api/workspaces/{ws}/conversations", json={})).json()["id"]
        r = await client.post(f"/api/workspaces/{ws}/conversations/{conv}/messages", json={"content": "go"})
        return await read_events(client, r.json()["run"]["id"])

    def out(events: list[dict]) -> str:
        return next(e for e in events if e["type"] == "tool.result")["output"]

    # Watch the attached video (frames are shown to the model).
    text = out(await run("view_video", {"video": vid["file_id"], "frames": 3}))
    assert text.startswith('"ref.mp4": 4.0 s. Showing 3 frames.')
    assert "frame 3" not in text and any("[Previews" in str(m.content) for m in SCRIPT["calls"][-1])

    # Edit the attached photo: it goes first, and the result is a new image (the upload isn't an asset).
    events = await run("generate_image", {"prompt": "Same photo, warmer light.", "asset_id": img["file_id"]})
    assert any(e["type"] == "asset.created" for e in events) and not any(e["type"] == "asset.updated" for e in events)
    assert IMAGE_CALLS[-1]["references"][0][0].startswith("edit-1-photo.jpg")

    # An attached video can only be taken after, not continued.
    assert "can only continue videos made here" in out(
        await run("generate_video", {"prompt": "Continue.", "asset_id": vid["file_id"]})
    )


async def test_reply_to_a_question_with_a_file(client, vision_agent):
    ws = (await signup(client))["workspaces"][0]["id"]
    img = (await upload(client, ws, jpeg(), "image/jpeg", "ref.jpg")).json()
    conv = (await client.post(f"/api/workspaces/{ws}/conversations", json={})).json()["id"]
    SCRIPT["call"] = {
        "name": "ask_question",
        "args": {
            "questions": [
                {
                    "question": "Which look?",
                    "header": "Look",
                    "options": [{"label": "Warm", "description": ""}, {"label": "Cool", "description": ""}],
                }
            ]
        },
    }
    r = await client.post(f"/api/workspaces/{ws}/conversations/{conv}/messages", json={"content": "an ad"})
    events = await read_events(client, r.json()["run"]["id"])
    assert events[-1]["status"] == "interrupted"
    r = await client.post(
        f"/api/workspaces/{ws}/conversations/{conv}/messages",
        json={"content": "like this one", "attachments": [img["file_id"]]},
    )
    assert r.status_code == 202, r.text
    events = await read_events(client, r.json()["run"]["id"])
    answer = next(e for e in events if e["type"] == "tool.result")["output"]  # the question's result
    assert "like this one" in answer and img["file_id"] in answer
