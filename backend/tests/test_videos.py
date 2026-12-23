import base64
from types import SimpleNamespace
from typing import Any

import pytest

from app.agent.factory import build_agent
from app.config import get_settings
from app.runtime import get_runtime
from app.services import media, review
from app.tools import all_tools, video_director_tools, videos
from tests.conftest import read_events, signup
from tests.test_creative import png
from tests.test_sandbox import SCRIPT, ExecModel

MP4 = b"\x00\x00\x00\x18ftypmp42" + bytes(range(256)) * 8  # stand-in bytes; nothing decodes them
CALLS: list[dict[str, Any]] = []
USAGE = {
    "total_input_tokens": 1000,
    "total_output_tokens": 46_336,
    "output_tokens_by_modality": [{"modality": "VIDEO", "tokens": 46_336}],
}


async def fake_gemini(**kw):  # type: ignore[no-untyped-def]
    CALLS.append(kw)
    return videos.VideoResult(f"int_{len(CALLS)}", MP4, USAGE)


def test_video_cost():
    # 8 s of 720p video (5,792 tokens a second) plus a short prompt.
    assert videos.video_cost(USAGE) == pytest.approx((1000 * 1.5 + 46_336 * 17.5) / 1e6)
    assert videos.video_cost(None) == 0
    no_breakdown = {"total_input_tokens": 0, "total_output_tokens": 1_000_000}
    assert videos.video_cost(no_breakdown) == pytest.approx(17.5)


def test_file_name_from_uri():
    uri = "https://generativelanguage.googleapis.com/v1beta/files/abc123:download?alt=media"
    assert videos._file_name(uri) == "files/abc123"


def test_offered_only_with_gemini_key(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "gemini_api_key", None)
    assert video_director_tools() == [] and "render_video_plan" not in [t.name for t in all_tools()]
    monkeypatch.setattr(s, "gemini_api_key", "g-test")
    main = [t.name for t in all_tools()]
    assert {"render_video_plan", "get_video_plan", "view_video"} <= set(main) and "generate_video" not in main
    director = [t.name for t in video_director_tools()]
    assert {"save_video_plan", "get_video_plan", "generate_video", "view_video", "view_image"} <= set(director)
    assert "render_video_plan" not in director


@pytest.fixture
async def video_agent(client, monkeypatch, tmp_path):
    s = get_settings()
    monkeypatch.setattr(s, "gemini_api_key", "g-test")
    monkeypatch.setattr(s, "media_dir", str(tmp_path))
    monkeypatch.setattr(videos, "call_gemini", fake_gemini)
    CALLS.clear()
    rt = get_runtime()
    rt.agents.override = build_agent(
        checkpointer=rt.checkpointer,
        store=rt.store,
        model=ExecModel(),
        sandbox=rt.agents.sandbox,
        extra_tools=video_director_tools(),  # so the scripted main agent can call the director's tools
    )
    yield
    rt.agents.override = None


async def _run(client, ws: str, args: dict, name: str = "generate_video") -> list[dict]:
    SCRIPT.clear()
    SCRIPT["call"] = {"name": name, "args": args}
    conv = (await client.post(f"/api/workspaces/{ws}/conversations", json={})).json()["id"]
    run = (await client.post(f"/api/workspaces/{ws}/conversations/{conv}/messages", json={"content": "go"})).json()[
        "run"
    ]["id"]
    return await read_events(client, run)


def _out(events: list[dict]) -> str:
    return next(e for e in events if e["type"] == "tool.result")["output"]


async def test_videos_are_assets_and_edits_are_versions(client, video_agent):
    ws = (await signup(client))["workspaces"][0]["id"]
    events = await _run(client, ws, {"prompt": "A serum drop falling in slow motion.", "title": "Serum reel"})
    assert events[-1]["status"] == "completed"
    created = next(e["asset"] for e in events if e["type"] == "asset.created")
    assert (
        created["kind"] == "video" and created["content_type"] == "video/mp4" and created["filename"].endswith(".mp4")
    )
    out = _out(events)
    assert "Made a video" in out and created["id"] in out and "/api/files/" not in out
    call = CALLS[-1]
    assert call["model"] == "gemini-omni-1.1-flash" and call["aspect"] == "9:16" and call["resolution"] == "720p"
    assert call["contents"] == [{"type": "text", "text": "A serum drop falling in slow motion."}]
    assert call["previous_interaction_id"] is None
    usage = [e for e in events if e["type"] == "usage"][-1]
    assert usage["tool_cost_usd"] == pytest.approx(videos.video_cost(USAGE))

    # Served with byte ranges, so browsers can play and seek it.
    r = await client.get(created["url"])
    assert r.status_code == 200 and r.content == MP4 and r.headers["accept-ranges"] == "bytes"
    r = await client.get(created["url"], headers={"Range": "bytes=0-99"})
    assert r.status_code == 206 and r.content == MP4[:100] and r.headers["content-range"] == f"bytes 0-99/{len(MP4)}"
    r = await client.get(created["url"], headers={"Range": "bytes=-10"})
    assert r.status_code == 206 and r.content == MP4[-10:]
    assert (await client.get(created["url"], headers={"Range": f"bytes={len(MP4)}-"})).status_code == 416

    # Editing it continues the stored interaction and saves a new version.
    events = await _run(client, ws, {"prompt": "Continue the scene.", "asset_id": created["id"]})
    assert CALLS[-1]["previous_interaction_id"] == "int_1"
    updated = next(e["asset"] for e in events if e["type"] == "asset.updated")
    assert updated["id"] == created["id"] and updated["version"] == 2
    events = await _run(client, ws, {"prompt": "Make it night.", "asset_id": created["id"]})
    assert CALLS[-1]["previous_interaction_id"] == "int_2"  # always the latest version


async def test_images_and_checks(client, video_agent, monkeypatch):
    ws = (await signup(client))["workspaces"][0]["id"]
    photo = png(32, 32)

    class FakeResponse:
        status_code = 200
        headers = {"content-type": "image/png"}
        content = photo

        def raise_for_status(self) -> None:
            return None

    class FakeClient:
        def __init__(self, **kw: Any) -> None:
            pass

        async def __aenter__(self):  # type: ignore[no-untyped-def]
            return self

        async def __aexit__(self, *a: Any) -> None:
            return None

        async def get(self, url: str) -> FakeResponse:
            return FakeResponse()

    import app.services.imaging as imaging

    monkeypatch.setattr(imaging.httpx, "AsyncClient", FakeClient)
    args = {
        "prompt": "<IMAGE_REF_0> on a beach.",
        "images": ["https://cdn.shopify.com/a.png", "https://cdn.shopify.com/b.png"],
        "aspect": "16:9",
        "resolution": "1080p",
    }
    await _run(client, ws, args)
    contents = CALLS[-1]["contents"]
    assert [c["type"] for c in contents] == ["image", "image", "text"]
    import io

    from PIL import Image

    sent = Image.open(io.BytesIO(base64.b64decode(contents[0]["data"])))
    assert sent.size == (512, 512) and contents[0]["mime_type"] == "image/png"  # small references are upscaled
    assert CALLS[-1]["aspect"] == "16:9" and CALLS[-1]["resolution"] == "1080p"

    assert "At most 6 images" in _out(await _run(client, ws, {"prompt": "x", "images": ["a"] * 7}))
    assert "Couldn't use an image" in _out(await _run(client, ws, {"prompt": "x", "images": ["not a url"]}))
    assert "No video with asset id" in _out(
        await _run(client, ws, {"prompt": "x", "asset_id": "00000000-0000-0000-0000-000000000000"})
    )

    async def failing(**kw):  # type: ignore[no-untyped-def]
        raise videos.VideoError("the generation ended as 'failed': blocked by safety filters")

    monkeypatch.setattr(videos, "call_gemini", failing)
    out = _out(await _run(client, ws, {"prompt": "x"}))
    assert out.startswith("Video generation failed (gemini-omni-1.1-flash)") and "safety" in out


async def test_call_gemini_inline_and_uri(monkeypatch):
    sent: list[dict] = []
    calls: dict[str, list] = {"get": [], "download": []}

    class Interactions:
        async def create(self, **kw):  # type: ignore[no-untyped-def]
            sent.append(kw)
            fmt = kw["response_format"]
            video = (
                SimpleNamespace(data=None, uri="https://x/v1beta/files/vid9:download?alt=media")
                if fmt.get("delivery") == "uri"
                else SimpleNamespace(data=base64.b64encode(MP4).decode(), uri=None)
            )
            return SimpleNamespace(id="int_7", status="completed", output_video=video, usage=USAGE, errors=None)

    class Files:
        async def get(self, *, name):  # type: ignore[no-untyped-def]
            calls["get"].append(name)
            return SimpleNamespace(state="FileState.PROCESSING" if len(calls["get"]) == 1 else "FileState.ACTIVE")

        async def download(self, *, file):  # type: ignore[no-untyped-def]
            calls["download"].append(file)
            return MP4

    class FakeClient:
        def __init__(self, **kw: Any) -> None:
            self.aio = SimpleNamespace(interactions=Interactions(), files=Files())

    from google import genai

    monkeypatch.setattr(genai, "Client", FakeClient)
    monkeypatch.setattr(videos, "FILE_POLL_SECONDS", 0)
    contents = [{"type": "text", "text": "p"}]
    r = await videos.call_gemini(
        model="gemini-omni-1.1-flash", contents=contents, aspect="9:16", resolution="720p", previous_interaction_id=None
    )
    assert r.data == MP4 and r.interaction_id == "int_7"
    assert sent[0]["background"] is False and sent[0]["store"] is True and "previous_interaction_id" not in sent[0]
    assert sent[0]["response_format"] == {"type": "video", "aspect_ratio": "9:16", "resolution": "720p"}
    r = await videos.call_gemini(
        model="m", contents=contents, aspect="16:9", resolution="4k", previous_interaction_id="int_7"
    )
    assert r.data == MP4 and sent[1]["previous_interaction_id"] == "int_7"
    assert sent[1]["response_format"]["delivery"] == "uri"
    assert calls["get"] == ["files/vid9", "files/vid9"] and calls["download"] == ["files/vid9"]

    async def blocked(**kw):  # type: ignore[no-untyped-def]
        return SimpleNamespace(
            id="int_8", status="failed", output_video=None, usage=None, errors=[SimpleNamespace(message="blocked")]
        )

    monkeypatch.setattr(Interactions, "create", lambda self, **kw: blocked(**kw))
    with pytest.raises(videos.VideoError, match="'failed': blocked"):
        await videos.call_gemini(
            model="m", contents=contents, aspect="9:16", resolution="720p", previous_interaction_id=None
        )


# --- Plans: real (tiny) MP4s so durations and joins are real -------------------------------------

_CLIPS: dict[int, bytes] = {}


def clip(seconds: int) -> bytes:
    """A silent 64x64 H.264 clip of exactly `seconds` seconds (cached)."""
    if seconds not in _CLIPS:
        import subprocess
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "c.mp4"
            subprocess.run(
                [media.ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                 "testsrc=size=64x64:rate=10", "-t", str(seconds), "-pix_fmt", "yuv420p", "-c:v", "libx264",
                 str(out)],
                check=True,
            )  # fmt: skip
            _CLIPS[seconds] = out.read_bytes()
    return _CLIPS[seconds]


def gemini_with_clips(full: bool = False):  # type: ignore[no-untyped-def]
    """A fake Omni: returns a clip of the requested length; a continuation returns just the new part,
    or (full=True) the whole video so far, as Omni can."""
    totals: dict[str, int] = {}

    async def fake(**kw):  # type: ignore[no-untyped-def]
        CALLS.append(kw)
        iid = f"int_{len(CALLS)}"
        total = totals.get(kw["previous_interaction_id"] or "", 0) + kw["duration"]
        totals[iid] = total
        return videos.VideoResult(iid, clip(total if full and kw["previous_interaction_id"] else kw["duration"]), USAGE)

    return fake


def _segment(label: str, seconds: int, **extra: Any) -> dict:
    return {
        "label": label,
        "what_happens": f"{label} happens.",
        "spoken": [f"{label} line."],
        "duration": seconds,
        "prompt": f"{seconds} second vertical phone video. {label}. Do not include: extra fingers, captions.",
        **extra,
    }


def _plan_id(out: str) -> str:
    import re

    return re.search(r"video plan (vplan_\w+)", out).group(1)  # type: ignore[union-attr]


async def test_plan_summary_and_validation(client, video_agent):
    ws = (await signup(client))["workspaces"][0]["id"]
    out = _out(
        await _run(
            client,
            ws,
            {
                "title": "Nuqra testimonial",
                "segments": [
                    _segment("Hook", 3, on_screen_text=["Teen saal ghalat"]),
                    _segment("Recommend", 7),
                ],
                "language": "Urdish",
                "notes": "A confession, then the fix.",
            },
            name="save_video_plan",
        )
    )
    assert "Nothing is rendered yet" in out and "Nuqra testimonial** (10 s, 9:16, one continuous take, Urdish)" in out
    assert "Says: “Hook line.”" in out and "On screen: “Teen saal ghalat”" in out
    assert "about $1.00 at 720p" in out and "Do not include" not in out  # prompts stay out of the summary
    assert not CALLS  # nothing rendered

    full = _out(await _run(client, ws, {"plan_id": _plan_id(out)}, name="get_video_plan"))
    assert "Do not include: extra fingers" in full
    too_long = _out(await _run(client, ws, {"title": "x", "segments": [_segment("A", 12)]}, name="save_video_plan"))
    assert "Saved video plan" not in too_long


async def test_render_chained_plan_joins_tails_and_redoes_from_a_segment(client, video_agent, monkeypatch):
    monkeypatch.setattr(videos, "call_gemini", gemini_with_clips())
    ws = (await signup(client))["workspaces"][0]["id"]
    segs = [_segment("Hook", 3), _segment("Story", 4), _segment("Close", 3)]
    pid = _plan_id(_out(await _run(client, ws, {"title": "Chain", "segments": segs}, name="save_video_plan")))

    events = await _run(client, ws, {"plan_id": pid}, name="render_video_plan")
    out = _out(events)
    assert f"Rendered plan {pid}" in out and "from 3 segments" in out
    assert [c["previous_interaction_id"] for c in CALLS] == [None, "int_1", "int_2"]
    assert [c["duration"] for c in CALLS] == [3, 4, 3]
    asset = next(e["asset"] for e in events if e["type"] == "asset.created")
    data = (await client.get(asset["url"])).content
    assert await media.duration(data) == pytest.approx(10, abs=0.3)  # tails joined on

    # Redo from segment 3: it continues from segment 2's interaction; segments 1-2 are kept.
    CALLS.clear()
    events = await _run(client, ws, {"plan_id": pid, "from_segment": 3}, name="render_video_plan")
    assert [c["previous_interaction_id"] for c in CALLS] == ["int_2"]
    updated = next(e["asset"] for e in events if e["type"] == "asset.updated")
    assert updated["id"] == asset["id"] and updated["version"] == 2


async def test_render_chained_plan_when_omni_returns_the_whole_video(client, video_agent, monkeypatch):
    monkeypatch.setattr(videos, "call_gemini", gemini_with_clips(full=True))
    ws = (await signup(client))["workspaces"][0]["id"]
    pid = _plan_id(
        _out(
            await _run(
                client, ws, {"title": "Full", "segments": [_segment("A", 4), _segment("B", 3)]}, name="save_video_plan"
            )
        )
    )
    events = await _run(client, ws, {"plan_id": pid}, name="render_video_plan")
    asset = next(e["asset"] for e in events if e["type"] == "asset.created")
    assert await media.duration((await client.get(asset["url"])).content) == pytest.approx(7, abs=0.3)  # not 11


async def test_render_cut_plan_in_parallel_and_redo_one_shot(client, video_agent, monkeypatch):
    monkeypatch.setattr(videos, "call_gemini", gemini_with_clips())
    ws = (await signup(client))["workspaces"][0]["id"]
    segs = [_segment("Macro", 3), _segment("Angle", 4), _segment("Hero", 5)]
    pid = _plan_id(
        _out(
            await _run(client, ws, {"title": "Hero film", "segments": segs, "sequence": "cuts"}, name="save_video_plan")
        )
    )
    events = await _run(client, ws, {"plan_id": pid}, name="render_video_plan")
    assert sorted(c["duration"] for c in CALLS) == [3, 4, 5]
    assert all(c["previous_interaction_id"] is None for c in CALLS)
    asset = next(e["asset"] for e in events if e["type"] == "asset.created")
    assert await media.duration((await client.get(asset["url"])).content) == pytest.approx(12, abs=0.3)

    # A revised plan keeps its clips, so one changed shot is the only one rendered again.
    segs[1] = _segment("Angle, lower", 4)
    await _run(
        client, ws, {"title": "Hero film", "segments": segs, "sequence": "cuts", "plan_id": pid}, name="save_video_plan"
    )
    CALLS.clear()
    await _run(client, ws, {"plan_id": pid, "from_segment": 2}, name="render_video_plan")
    assert [c["contents"][-1]["text"].split(". ")[1] for c in CALLS] == ["Angle, lower"]


async def test_cut_plan_keeps_finished_shots_when_one_fails(client, video_agent, monkeypatch):
    good = gemini_with_clips()

    async def flaky(**kw):  # type: ignore[no-untyped-def]
        if "Angle" in kw["contents"][-1]["text"] and not flaky.retried:  # type: ignore[attr-defined]
            flaky.retried = True  # type: ignore[attr-defined]
            raise videos.VideoError("the generation ended as 'failed'")
        return await good(**kw)

    flaky.retried = False  # type: ignore[attr-defined]
    monkeypatch.setattr(videos, "call_gemini", flaky)
    ws = (await signup(client))["workspaces"][0]["id"]
    segs = [_segment("Macro", 3), _segment("Angle", 4), _segment("Hero", 5)]
    pid = _plan_id(
        _out(await _run(client, ws, {"title": "Film", "segments": segs, "sequence": "cuts"}, name="save_video_plan"))
    )
    out = _out(await _run(client, ws, {"plan_id": pid}, name="render_video_plan"))
    assert out.startswith("Segment 2 failed") and "from_segment=2" in out
    CALLS.clear()
    out = _out(await _run(client, ws, {"plan_id": pid, "from_segment": 2}, name="render_video_plan"))
    assert f"Rendered plan {pid}" in out and len(CALLS) == 1


async def test_video_review_is_reported(client, video_agent, monkeypatch):
    monkeypatch.setattr(videos, "call_gemini", gemini_with_clips())
    seen: dict[str, Any] = {}

    async def fake_review(**kw):  # type: ignore[no-untyped-def]
        seen.update(kw)
        return review.Verdict(passed=False, problems=["a third hand in the hook"], fix="One hand on the product.")

    monkeypatch.setattr(review, "enabled", lambda: True)
    monkeypatch.setattr(review, "review", fake_review)
    ws = (await signup(client))["workspaces"][0]["id"]
    segs = [_segment("Hook", 3, on_screen_text=["Wait"]), _segment("Close", 3)]
    pid = _plan_id(_out(await _run(client, ws, {"title": "R", "segments": segs}, name="save_video_plan")))
    out = _out(await _run(client, ws, {"plan_id": pid}, name="render_video_plan"))
    assert "Quality check found: a third hand in the hook. Suggested fix: One hand on the product." in out
    assert seen["kind"] == "video" and len(seen["rendered"]) == 6 and seen["words"] == ["Wait"]


async def test_blocked_continuation_retries_without_stills(client, video_agent, monkeypatch):
    ws = (await signup(client))["workspaces"][0]["id"]
    created = next(
        e["asset"] for e in await _run(client, ws, {"prompt": "A creator talks."}) if e["type"] == "asset.created"
    )

    async def strict(**kw):  # type: ignore[no-untyped-def]
        CALLS.append(kw)
        if any(c["type"] == "image" for c in kw["contents"]):
            raise videos.VideoError("400 content_blocked: prohibited use policy")
        return videos.VideoResult("int_next", MP4, USAGE)

    async def photo(ref, workspace_id):  # type: ignore[no-untyped-def]
        from app.services.imaging import LoadedImage

        return LoadedImage(data=png(400, 400), content_type="image/png", filename="p.png")

    monkeypatch.setattr(videos, "call_gemini", strict)
    monkeypatch.setattr(videos, "load_image", photo)
    CALLS.clear()
    events = await _run(
        client,
        ws,
        {
            "prompt": "Continue. She lifts the Serum <IMAGE_REF_0> to the lens.",
            "asset_id": created["id"],
            "images": ["p"],
        },
    )
    assert "Updated the video" in _out(events)
    assert len(CALLS) == 2 and CALLS[1]["contents"] == [
        {"type": "text", "text": "Continue. She lifts the Serum to the lens."}
    ]


def test_media_join_and_frames():
    import asyncio

    async def go() -> None:
        joined = await media.join([clip(3), clip(4)])
        assert await media.duration(joined) == pytest.approx(7, abs=0.3)
        frames = await media.frames(joined, 3)
        assert len(frames) == 3 and all(f[:2] == b"\xff\xd8" for f in frames)  # JPEGs
        with pytest.raises(media.MediaError):
            await media.duration(b"not a video")

    asyncio.run(go())


async def test_scripted_demo_plans_then_renders_a_video(client, monkeypatch, tmp_path):
    s = get_settings()
    monkeypatch.setattr(s, "gemini_api_key", "g-test")
    monkeypatch.setattr(s, "media_dir", str(tmp_path))
    monkeypatch.setattr(videos, "call_gemini", gemini_with_clips())
    monkeypatch.setattr(s, "director_model", "scripted:demo")  # the offline demo directs too
    CALLS.clear()
    rt = get_runtime()
    rt.agents.override = build_agent(
        model_id="scripted:demo", checkpointer=rt.checkpointer, store=rt.store, sandbox=rt.agents.sandbox
    )
    try:
        ws = (await signup(client))["workspaces"][0]["id"]
        conv = (await client.post(f"/api/workspaces/{ws}/conversations", json={})).json()["id"]

        async def say(text: str) -> list[dict]:
            r = await client.post(f"/api/workspaces/{ws}/conversations/{conv}/messages", json={"content": text})
            return await read_events(client, r.json()["run"]["id"])

        events = await say("Make me a video for the serum")
        assert events[-1]["status"] == "completed" and not CALLS
        assert any(e.get("subagent_type") == "video-director" for e in events)
        text = "".join(e["text"] for e in events if e["type"] == "message.delta" and e["agent"] == "main")
        assert "Three years of the wrong serum." in text and "Shall I render it?" in text

        events = await say("Looks good, render it")
        assert events[-1]["status"] == "completed"
        assert [c["previous_interaction_id"] for c in CALLS] == [None, "int_1"]
        assert any(e["type"] == "asset.created" and e["asset"]["kind"] == "video" for e in events)
    finally:
        rt.agents.override = None
