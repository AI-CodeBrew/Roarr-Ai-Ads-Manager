import base64
import io
from types import SimpleNamespace
from typing import Any

import pytest
from langchain_core.messages import HumanMessage
from PIL import Image

from app.agent.factory import build_agent
from app.config import get_settings
from app.runtime import get_runtime
from app.services.imaging import check_custom_size, flatten_transparency, size_for
from app.tools import image_director_tools, images, read_tools
from tests.conftest import read_events, signup
from tests.test_sandbox import SCRIPT, ExecModel


def png(w: int, h: int, color: tuple[int, ...] = (200, 180, 160)) -> bytes:
    out = io.BytesIO()
    Image.new("RGBA" if len(color) == 4 else "RGB", (w, h), color).save(out, "PNG")
    return out.getvalue()


CALLS: list[dict[str, Any]] = []


async def fake_openai(**kw):  # type: ignore[no-untyped-def]
    CALLS.append(kw)
    return SimpleNamespace(
        data=[SimpleNamespace(b64_json=base64.b64encode(png(64, 80)).decode()) for _ in range(kw["n"])],
        usage={"input_tokens": 10, "output_tokens": 100, "input_tokens_details": {"text_tokens": 10}},
    )


def test_sizes():
    assert size_for("4:5", "gpt-image-2.5-flare") == "1024x1280"
    assert size_for("9:16", "gpt-image-2.5-sunburst") == "1008x1792"
    assert size_for("4:5", "gpt-image-2") == "1024x1536"  # older models: nearest preset
    assert size_for("1:1", "gpt-image-2.5-flare", "1088x1360") == "1088x1360"
    assert check_custom_size("1080x1350", "gpt-image-2.5-flare")  # not multiples of 16
    assert check_custom_size("4000x1600", "gpt-image-2.5-flare")
    assert check_custom_size("3840x960", "gpt-image-2.5-flare")  # 4:1
    assert check_custom_size("1088x1360", "gpt-image-2") is not None
    with pytest.raises(ValueError):
        size_for("5:4", "gpt-image-2.5-flare")


@pytest.fixture
async def creative_agent(client, monkeypatch, tmp_path):
    s = get_settings()
    monkeypatch.setattr(s, "openai_api_key", "sk-test")
    monkeypatch.setattr(s, "media_dir", str(tmp_path))
    monkeypatch.setattr(images, "call_openai", fake_openai)
    CALLS.clear()
    rt = get_runtime()

    def use(model_id: str) -> None:
        rt.agents.override = build_agent(
            checkpointer=rt.checkpointer,
            store=rt.store,
            model=ExecModel(),
            sandbox=rt.agents.sandbox,
            model_id=model_id,
            extra_tools=image_director_tools(),
        )

    use("openai:gpt-6-luna")  # a vision model
    yield use
    rt.agents.override = None


async def _call(client, ws: str, name: str, args: dict) -> list[dict]:
    SCRIPT.clear()
    SCRIPT["call"] = {"name": name, "args": args}
    conv = (await client.post(f"/api/workspaces/{ws}/conversations", json={})).json()["id"]
    run = (await client.post(f"/api/workspaces/{ws}/conversations/{conv}/messages", json={"content": "go"})).json()[
        "run"
    ]["id"]
    return await read_events(client, run)


def _images_shown(call: list) -> list[dict]:
    last = call[-1]
    if not isinstance(last, HumanMessage) or not isinstance(last.content, list):
        return []
    return [b for b in last.content if isinstance(b, dict) and b.get("type") == "image"]


async def test_tools_offered(monkeypatch):
    assert "view_image" in [t.name for t in read_tools()]
    monkeypatch.setattr(get_settings(), "openai_api_key", "sk-test")
    assert "compose_image" not in [t.name for t in image_director_tools()]  # GPT Image renders the words itself


def test_flatten_transparency():
    dark_logo = Image.new("RGBA", (40, 20), (0, 0, 0, 0))
    dark_logo.paste((20, 20, 20, 255), (10, 5, 30, 15))
    buf = io.BytesIO()
    dark_logo.save(buf, "PNG")
    flat = Image.open(io.BytesIO(flatten_transparency(buf.getvalue()))).convert("RGB")
    assert flat.getpixel((0, 0)) == (255, 255, 255) and flat.getpixel((20, 10)) == (20, 20, 20)
    light_logo = Image.new("RGBA", (40, 20), (0, 0, 0, 0))
    light_logo.paste((250, 250, 250, 255), (10, 5, 30, 15))
    buf = io.BytesIO()
    light_logo.save(buf, "PNG")
    assert Image.open(io.BytesIO(flatten_transparency(buf.getvalue()))).convert("RGB").getpixel((0, 0)) == (17, 17, 17)
    assert flatten_transparency(png(10, 10)) is None  # opaque: left alone


def test_render_prompt_pins():
    prompt = images.with_fidelity("A serum on stone.", ["edit", "product", "product", "style", "logo"])
    assert prompt.startswith("A serum on stone.")
    assert "Attached images, in order: Image 1 is the image to edit. Images 2-3 are the product photos" in prompt
    assert "Image 4 is style or layout references" in prompt and "Image 5 is the brand logo." in prompt
    for pin in (images.PRODUCT_FIDELITY, images.LOGO_FIDELITY, images.EDIT_PRESERVE, images.POSE_BAN):
        assert pin in prompt
    # Already stated by the image director: not repeated.
    stated = "Keep it with pixel-perfect fidelity. The last attached image is the brand logo; top left."
    assert images.PRODUCT_FIDELITY not in images.with_fidelity(stated, ["product", "logo"])
    assert images.LOGO_FIDELITY not in images.with_fidelity(stated, ["product", "logo"])
    assert images.with_fidelity("Plain.", []) == f"Plain.\n\n{images.POSE_BAN}"


async def test_render_contract_and_previews(client, creative_agent):
    ws = (await signup(client))["workspaces"][0]["id"]
    s = get_settings()

    events = await _call(client, ws, "generate_image", {"prompt": "serum on stone", "aspect": "4:5"})
    assert events[-1]["status"] == "completed", [e for e in events if e["type"] in ("error", "run.finished")]
    assert CALLS[-1]["model"] == s.image_model == "gpt-image-2.5-flare"
    assert CALLS[-1]["size"] == "1024x1280" and CALLS[-1]["quality"] == "medium" and not CALLS[-1]["references"]
    # The model's next call shows it the render it just made.
    shown = _images_shown(SCRIPT["calls"][1])
    assert len(shown) == 1 and shown[0]["mime_type"] == "image/jpeg"
    asset_id = next(e for e in events if e["type"] == "asset.created")["asset"]["id"]
    events = await _call(client, ws, "generate_image", {"prompt": "logo", "title": "Logo"})
    logo_id = next(e for e in events if e["type"] == "asset.created")["asset"]["id"]

    # References go in the contract order: anchor, product, style, logo last; the prompt gets the map and pins.
    args = {
        "prompt": "Lifestyle scene.",
        "product_images": [asset_id, asset_id],
        "style_images": [logo_id],
        "anchor_image": asset_id,
        "logo": logo_id,
    }
    await _call(client, ws, "generate_image", args)
    names = [r[0].split("-")[0] for r in CALLS[-1]["references"]]
    assert names == ["anchor", "product", "product", "style", "logo"]
    assert "Images 2-3 are the product photos" in CALLS[-1]["prompt"]
    assert images.LOGO_FIDELITY in CALLS[-1]["prompt"] and CALLS[-1]["model"] == s.image_model

    # An edit attaches the image first, keeps everything else, and saves a new version.
    events = await _call(client, ws, "generate_image", {"prompt": "Warmer light.", "asset_id": asset_id})
    assert CALLS[-1]["references"][0][0].startswith("edit-") and images.EDIT_PRESERVE in CALLS[-1]["prompt"]
    assert next(e for e in events if e["type"] == "asset.updated")["asset"]["version"] == 2

    events = await _call(client, ws, "generate_image", {"prompt": "x", "product_images": ["a"] * 6})
    assert "At most 5 product photos" in next(e for e in events if e["type"] == "tool.result")["output"]
    events = await _call(client, ws, "generate_image", {"prompt": "x", "size": "1080x1350"})
    assert "multiples of 16" in next(e for e in events if e["type"] == "tool.result")["output"]

    # view_image shows earlier assets too.
    events = await _call(client, ws, "view_image", {"images": [asset_id]})
    out = next(e for e in events if e["type"] == "tool.result")["output"]
    assert "Image 1:" in out and "64x80" in out
    assert len(_images_shown(SCRIPT["calls"][1])) == 1


async def test_no_previews_for_models_without_vision(client, creative_agent):
    creative_agent("deepseek:deepseek-v4-flash")
    ws = (await signup(client))["workspaces"][0]["id"]
    await _call(client, ws, "generate_image", {"prompt": "serum"})
    assert _images_shown(SCRIPT["calls"][1]) == []


def _out(events: list[dict]) -> str:
    return next(e for e in events if e["type"] == "tool.result")["output"]


def _image(label: str, **kw: Any) -> dict:
    return {
        "label": label,
        "concept": f"{label} concept",
        "on_image_text": ["Glow, bottled."],
        "prompt": f"{label}: the serum on warm travertine in low morning sun, a long soft shadow.",
        "aspect": "4:5",
        **kw,
    }


async def test_image_plan_flow(client, creative_agent):
    ws = (await signup(client))["workspaces"][0]["id"]
    events = await _call(client, ws, "generate_image", {"prompt": "product photo", "title": "Product"})
    product = next(e for e in events if e["type"] == "asset.created")["asset"]["id"]
    CALLS.clear()

    # Saving a plan renders nothing and returns what the merchant needs to judge it, not the prompts.
    plan = {
        "title": "Serum shoot",
        "sequence": "anchor",
        "logo": product,
        "images": [
            _image("Hero", product_images=[product], use_logo=True),
            _image("Macro", product_images=[product]),
            _image("Lifestyle", product_images=[product]),
        ],
    }
    out = _out(await _call(client, ws, "save_image_plan", plan))
    plan_id = out.split("image plan ")[1].split(".")[0]
    assert plan_id.startswith("plan_") and not CALLS
    assert "1. **Hero** (4:5): Hero concept" in out and "“Glow, bottled.”" in out and "Logo: yes" in out
    assert "travertine" not in out  # prompts stay out of the summary
    assert "travertine" in _out(await _call(client, ws, "get_image_plan", {"plan_id": plan_id}))

    # Rendering an anchor set: image 1 first, then attached first to the others.
    events = await _call(client, ws, "render_image_plan", {"plan_id": plan_id})
    assert events[-1]["status"] == "completed"
    created = [e["asset"] for e in events if e["type"] == "asset.created"]
    assert sorted(a["title"] for a in created) == ["Hero", "Lifestyle", "Macro"]
    assert len(CALLS) == 3 and "Hero:" in CALLS[0]["prompt"]
    assert [r[0].split("-")[0] for r in CALLS[0]["references"]] == ["product", "logo"]
    for call in CALLS[1:]:
        assert [r[0].split("-")[0] for r in call["references"]] == ["anchor", "product"]
    assert "Rendered 3 of 3 images" in _out(events)

    # Redoing one image saves a new version of its asset, matched to the anchor already rendered.
    CALLS.clear()
    events = await _call(client, ws, "render_image_plan", {"plan_id": plan_id, "images": [3]})
    updated = next(e for e in events if e["type"] == "asset.updated")["asset"]
    assert updated["title"] == "Lifestyle" and updated["version"] == 2
    assert len(CALLS) == 1 and CALLS[0]["references"][0][0].startswith("anchor-")

    # Revising the plan keeps its id; the summary shows what's rendered.
    plan["images"][1]["on_image_text"] = []
    out = _out(await _call(client, ws, "save_image_plan", {**plan, "plan_id": plan_id}))
    assert f"Updated image plan {plan_id}" in out and "Words: none" in out and "Rendered: asset" in out


async def test_image_plan_checks(client, creative_agent):
    ws = (await signup(client))["workspaces"][0]["id"]
    out = _out(
        await _call(client, ws, "save_image_plan", {"title": "x", "images": [_image("A")], "sequence": "anchor"})
    )
    assert "needs at least 2 images" in out
    out = _out(await _call(client, ws, "save_image_plan", {"title": "x", "images": [_image("A", use_logo=True)]}))
    assert "has no `logo`" in out
    assert "No image plan" in _out(await _call(client, ws, "render_image_plan", {"plan_id": "plan_00000000"}))
    # Plans belong to their workspace.
    out = _out(await _call(client, ws, "save_image_plan", {"title": "x", "images": [_image("A")]}))
    plan_id = out.split("image plan ")[1].split(".")[0]
    await client.post("/api/auth/logout")
    other = (await signup(client, email="other@store.com", name="Omar"))["workspaces"][0]["id"]
    assert "No image plan" in _out(await _call(client, other, "get_image_plan", {"plan_id": plan_id}))


async def test_failed_review_redoes_an_image_once(client, creative_agent, monkeypatch):
    from app.services import review

    verdicts = [
        review.Verdict(passed=False, problems=["the label is misspelled"], fix="Spell the label exactly."),
        review.Verdict(passed=True),
    ]
    seen: list[dict] = []

    async def fake_review(**kw):  # type: ignore[no-untyped-def]
        seen.append(kw)
        return verdicts.pop(0)

    monkeypatch.setattr(review, "enabled", lambda: True)
    monkeypatch.setattr(review, "review", fake_review)
    ws = (await signup(client))["workspaces"][0]["id"]
    out = _out(await _call(client, ws, "save_image_plan", {"title": "x", "images": [_image("Hero"), _image("Macro")]}))
    plan_id = out.split("image plan ")[1].split(".")[0]
    CALLS.clear()
    events = await _call(client, ws, "render_image_plan", {"plan_id": plan_id})
    out = _out(events)
    # One image failed its check and was redone with the fix as a new version; the other passed.
    assert len(CALLS) == 3 and sum("Fix: Spell the label exactly." in c["prompt"] for c in CALLS) == 1
    assert "check found: the label is misspelled; redone once with the fix" in out and "(checked)" in out
    assert any(e["type"] == "asset.updated" and e["asset"]["version"] == 2 for e in events)
    assert seen[0]["kind"] == "image" and seen[0]["words"] == ["Glow, bottled."]


async def test_review_service_fails_open(monkeypatch):
    from app.services import review

    s = get_settings()
    monkeypatch.setattr(s, "review_renders", True)
    monkeypatch.setattr(s, "openai_api_key", None)
    assert not review.enabled()  # no key for the reviewer's model
    assert await review.review(kind="image", rendered=[png(10, 10)], product_photos=[], words=[], brief="x") is None
    monkeypatch.setattr(s, "openai_api_key", "sk-test")
    assert review.enabled()
    monkeypatch.setattr(s, "review_renders", False)
    assert not review.enabled()

    class Broken:
        def with_structured_output(self, schema):  # type: ignore[no-untyped-def]
            return self

        async def ainvoke(self, messages):  # type: ignore[no-untyped-def]
            raise RuntimeError("provider down")

    import app.agent.models as models

    monkeypatch.setattr(s, "review_renders", True)
    monkeypatch.setattr(models, "make_model", lambda *a, **k: Broken())
    assert await review.review(kind="video", rendered=[png(10, 10)], product_photos=[], words=["Hi"], brief="x") is None

    captured: list = []

    class Good(Broken):
        async def ainvoke(self, messages):  # type: ignore[no-untyped-def]
            captured.extend(messages)
            return review.Verdict(passed=True)

    monkeypatch.setattr(models, "make_model", lambda *a, **k: Good())
    verdict = await review.review(
        kind="video", rendered=[png(10, 10)] * 2, product_photos=[png(8, 8)], words=["Hi"], brief="b"
    )
    assert verdict is not None and verdict.passed
    blocks = captured[0].content
    assert [b["type"] for b in blocks] == ["text", "image", "image", "image"]
    assert "2 frames spread across it" in blocks[0]["text"] and "“Hi”" in blocks[0]["text"]
