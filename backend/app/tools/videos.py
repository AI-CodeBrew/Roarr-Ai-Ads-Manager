"""Video with Google's Gemini Omni (gemini-omni-1.1-flash): one clip per call, up to 10 seconds.

One call to the Gemini Interactions API per clip: a text prompt, optionally with images (product
photos to keep exact, a start frame, first and last frames, or subject references tagged
<IMAGE_REF_n>). The model also makes the audio (music, ambience, speech) from the prompt. The call is
synchronous (`background=false`, `stream=false`, the Omni docs' fastest path) and stored, so a clip
can be continued: the next call passes its interaction id as `previous_interaction_id`, which keeps
the same people, place and product. That's how longer videos are built (see `video_plans`).

Lessons carried over from e-com-world's Omni renderer:
- `response_format.duration` sets the clip length ("3s"..."10s").
- A continuation sends no aspect ratio and no uploaded video; product stills are fine.
- Some words get continuations blocked (lip-sync, chest, torso...): they're removed from
  continuation prompts.
- Reference images under 300 px on the short side are upscaled to 512 px.
- A continuation blocked as likeness synthesis (stills of a person next to the earlier clip) is
  retried once without the stills.

Output comes back inline for 360p and 720p; 1080p and 4k use URI delivery (the docs advise it above
4 MB), polled until ACTIVE and downloaded. Videos are assets (kind "video", MP4) shown in the asset
panel, never inline in the chat.
"""

import asyncio
import base64
import contextlib
import io
import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx
from langchain.tools import ToolRuntime
from langchain_core.callbacks import adispatch_custom_event
from langchain_core.tools import tool
from PIL import Image

from app.agent.context import RunContext
from app.config import get_settings
from app.db.session import SessionLocal
from app.services import assets as asset_svc
from app.services import media
from app.services.files import read_file, save_file
from app.services.imaging import LoadedImage, load_image

# USD per 1M tokens for gemini-omni-1.1-flash (paid tier list prices): input of any kind, video output,
# other output (text and thinking). 720p video is billed at 5,792 tokens a second (about $0.10/s).
PRICES = {"input": 1.50, "video_output": 17.50, "other_output": 9.00}
MAX_IMAGES = 6
MIN_SECONDS, MAX_SECONDS = 3, 10
TIMEOUT_SECONDS = 900
FILE_POLL_SECONDS = 5
ATTEMPTS = 3
MIN_REFERENCE_EDGE, UPSCALE_EDGE = 300, 512
# A continuation at least this share of the expected length is the whole video, not just the new part.
CONTINUED_FULL_RATIO = 0.8

VideoAspect = Literal["9:16", "16:9"]
VideoResolution = Literal["360p", "720p", "1080p", "4k"]

# Phrases that get a continuation blocked (from e-com-world's Omni renderer).
CONTINUATION_BLOCKERS = (
    r"\bspeaks on camera\b",
    r"\bspoken on camera\b",
    r"\blip[- ]sync(?:ed|ing)?\b",
    r"\bmouth moving\b",
    r"\(exact model from the reference image\)",
    r"\bpalming\b",
    r"\bchest\b",
    r"\btorso\b",
    r"\bbust\b",
)
_TRANSIENT = ("timeout", "timed out", "temporarily unavailable", "unavailable", "connection reset", "429", "500",
              "502", "503", "504", "connecterror", "readtimeout")  # fmt: skip


def _get(obj: Any, name: str, default: Any = None) -> Any:
    return obj.get(name, default) if isinstance(obj, dict) else getattr(obj, name, default)


def video_cost(usage: Any) -> float:
    """Estimated USD for one generation from the interaction's `usage`."""
    if not usage:
        return 0.0
    input_tokens = int(_get(usage, "total_input_tokens") or 0)
    total_out = int(_get(usage, "total_output_tokens") or 0) + int(_get(usage, "total_thought_tokens") or 0)
    by_modality = _get(usage, "output_tokens_by_modality") or []
    video_out = sum(
        int(_get(m, "tokens") or 0) for m in by_modality if "video" in str(_get(m, "modality") or "").lower()
    )
    if not by_modality:
        video_out = int(_get(usage, "total_output_tokens") or 0)  # no breakdown: count it all as video
    other_out = max(total_out - video_out, 0)
    return (
        input_tokens * PRICES["input"] + video_out * PRICES["video_output"] + other_out * PRICES["other_output"]
    ) / 1e6


def scrub_continuation(prompt: str) -> str:
    text = prompt
    for pattern in CONTINUATION_BLOCKERS:
        text = re.sub(pattern, "", text, flags=re.IGNORECASE)
    return re.sub(r"[ \t]{2,}", " ", text).strip()


@dataclass
class VideoResult:
    interaction_id: str
    data: bytes
    usage: Any = None


class VideoError(RuntimeError):
    pass


def _file_name(uri: str) -> str:
    """'https://.../v1beta/files/abc123:download?alt=media' -> 'files/abc123'."""
    tail = uri.split("/files/", 1)[-1]
    return "files/" + tail.split(":", 1)[0].split("?", 1)[0]


def _blocked(exc: BaseException) -> bool:
    text = str(getattr(exc, "message", None) or exc).lower()
    return "content_blocked" in text or "prohibited use" in text


def _transient(exc: BaseException) -> bool:
    text = str(exc).lower()
    return not isinstance(exc, VideoError) and any(marker in text for marker in _TRANSIENT)


OMNI_API_VERSION = "v1beta"


async def call_gemini(
    *,
    model: str,
    contents: list[dict[str, Any]],
    aspect: str,
    resolution: str,
    duration: int | None = None,
    previous_interaction_id: str | None = None,
) -> VideoResult:
    """One Interactions API call (retried on transient errors). Separate so tests can replace it."""
    from google import genai

    # Omni lives on v1beta. google-genai 3.0 changed its default to v1 (where Omni is "not found"), so the
    # version is explicit rather than left to the library.
    client = genai.Client(api_key=get_settings().gemini_api_key, http_options={"api_version": OMNI_API_VERSION})
    response_format: dict[str, Any] = {"type": "video", "resolution": resolution}
    if not previous_interaction_id:
        response_format["aspect_ratio"] = aspect  # a continuation keeps the first clip's frame
    if duration:
        response_format["duration"] = f"{duration}s"
    if resolution in ("1080p", "4k"):
        response_format["delivery"] = "uri"
    kwargs: dict[str, Any] = {
        "model": model,
        "input": contents,
        "response_format": response_format,
        "background": False,
        "stream": False,
        "store": True,  # so the clip can be continued, edited or extended in a later call
        "timeout": TIMEOUT_SECONDS,
    }
    if previous_interaction_id:
        kwargs["previous_interaction_id"] = previous_interaction_id
    for attempt in range(1, ATTEMPTS + 1):
        try:
            return await _create(client, kwargs)
        except Exception as exc:
            if attempt == ATTEMPTS or not _transient(exc):
                raise
            await asyncio.sleep(2**attempt)
    raise AssertionError("unreachable")


async def _create(client: Any, kwargs: dict[str, Any]) -> VideoResult:
    interaction = await client.aio.interactions.create(**kwargs)
    status = str(_get(interaction, "status") or "")
    if status and status != "completed":
        errors = "; ".join(str(_get(e, "message") or e) for e in _get(interaction, "errors") or [])
        raise VideoError(f"the generation ended as '{status}'" + (f": {errors}" if errors else ""))
    video = _get(interaction, "output_video")
    if video is None:
        text = _get(interaction, "output_text") or ""
        raise VideoError("no video came back" + (f" (the model said: {text[:300]})" if text else ""))
    if _get(video, "data"):
        data = base64.b64decode(_get(video, "data"))
    elif _get(video, "uri"):
        name = _file_name(_get(video, "uri"))
        deadline = time.monotonic() + TIMEOUT_SECONDS
        while True:
            file = await client.aio.files.get(name=name)
            state = str(_get(file, "state") or "")
            if state.endswith("ACTIVE"):
                break
            if state.endswith("FAILED"):
                raise VideoError("the video file failed to process")
            if time.monotonic() > deadline:
                raise VideoError("the video file was still processing after 15 minutes")
            await asyncio.sleep(FILE_POLL_SECONDS)
        data = await client.aio.files.download(file=name) or b""
    else:
        raise VideoError("the video came back empty")
    return VideoResult(str(_get(interaction, "id") or ""), data, _get(interaction, "usage"))


def _image_part(img: LoadedImage) -> dict[str, Any]:
    """An inline image for Omni: PNG or JPEG, at least 300 px on the short side."""
    data, mime = img.data, img.content_type
    with Image.open(io.BytesIO(data)) as im:
        short = min(im.size)
        if short < MIN_REFERENCE_EDGE or mime not in ("image/png", "image/jpeg"):
            scale = UPSCALE_EDGE / short if short < MIN_REFERENCE_EDGE else 1.0
            out = im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB")
            if scale != 1.0:
                out = out.resize((round(im.width * scale), round(im.height * scale)), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            out.save(buf, "PNG")
            data, mime = buf.getvalue(), "image/png"
    return {"type": "image", "data": base64.b64encode(data).decode(), "mime_type": mime}


async def image_parts(refs: list[str], workspace_id: uuid.UUID) -> list[dict[str, Any]]:
    parts = []
    for ref in refs:
        img = await load_image(ref, workspace_id)
        if "svg" in img.content_type:
            raise ValueError(f"{ref[:80]} is an SVG; use a PNG or JPG")
        parts.append(await asyncio.to_thread(_image_part, img))
    return parts


@dataclass
class ClipRequest:
    prompt: str
    aspect: str = "9:16"
    resolution: str = "720p"
    duration: int | None = None
    images: list[str] = field(default_factory=list)
    previous_interaction_id: str | None = None


async def render_clip(ctx: RunContext, req: ClipRequest) -> VideoResult:
    """One Omni clip, with its cost reported. Raises on any failure."""
    s = get_settings()
    prompt = scrub_continuation(req.prompt) if req.previous_interaction_id else req.prompt
    contents = [*await image_parts(req.images, uuid.UUID(ctx.workspace_id)), {"type": "text", "text": prompt}]
    call = {
        "model": s.video_model,
        "aspect": req.aspect,
        "resolution": req.resolution,
        "duration": req.duration,
        "previous_interaction_id": req.previous_interaction_id,
    }
    try:
        result = await call_gemini(contents=contents, **call)
    except Exception as exc:
        # A continuation with stills of a person (on-model photos too) can be blocked as likeness
        # synthesis. The earlier clip already carries the product, so retry once on the prompt alone.
        if not (req.previous_interaction_id and req.images and _blocked(exc)):
            raise
        bare = re.sub(r"\s*<IMAGE_REF_\d+>", "", prompt)
        result = await call_gemini(contents=[{"type": "text", "text": bare}], **call)
    if not result.data:
        raise VideoError("the video came back empty")
    cost = video_cost(result.usage)
    if cost:
        with contextlib.suppress(RuntimeError):
            await adispatch_custom_event("kluck_cost", {"usd": cost, "source": "gemini-video"})
    return result


def _user(ctx: RunContext) -> uuid.UUID | None:
    return uuid.UUID(ctx.user_id) if ctx.user_id and ctx.user_id != "None" else None


async def save_video(
    ctx: RunContext, data: bytes, *, title: str, meta: dict[str, Any], version_of: str | None = None
) -> tuple[str, str, int, bool]:
    """Save as a new video asset, or a new version of `version_of`. Returns (asset id, file id, version,
    created) and announces it to the asset panel."""
    workspace_id = uuid.UUID(ctx.workspace_id)
    async with SessionLocal() as db:
        target = await asset_svc.get_asset(db, version_of, workspace_id) if version_of else None
        if target is not None:
            file = await asset_svc.add_version(
                db, target, data=data, content_type="video/mp4", created_by=_user(ctx), title=None, meta=meta
            )
            await asset_svc.announce(target, file, created=False)
            return str(target.id), str(file.id), file.version, False
        asset, file = await asset_svc.create_asset(
            db,
            workspace_id=workspace_id,
            conversation_id=uuid.UUID(ctx.conversation_id),
            created_by=_user(ctx),
            kind="video",
            title=title,
            data=data,
            content_type="video/mp4",
            meta=meta,
        )
        await asset_svc.announce(asset, file, created=True)
        return str(asset.id), str(file.id), 1, True


def short_title(title: str, fallback: str) -> str:
    name = " ".join((title or fallback).split())
    return name if len(name) <= 60 else name[:57].rstrip() + "…"


@tool
async def generate_video(
    prompt: str,
    runtime: ToolRuntime[RunContext],
    title: str = "",
    aspect: VideoAspect = "9:16",
    resolution: VideoResolution = "720p",
    duration: int | None = None,
    images: list[str] | None = None,
    asset_id: str | None = None,
) -> str:
    """Render one clip now with Gemini Omni (up to 10 seconds, with sound), or edit or extend a video
    made here. New videos go through a plan instead (`save_video_plan`, rendered after the merchant
    approves); use this for edits and extensions of an existing video (`asset_id`), and for a quick
    one-off when asked for one without a plan. Takes a minute or more.

    - `prompt`: the finished clip prompt (see the video-direction skill). For edits, describe only
      the change and add "Keep everything else the same."; "Continue the scene." extends.
    - `images`: up to 6 (Shopify photo URLs, image asset ids, file ids), referred to in the prompt as
      <IMAGE_REF_0>, <IMAGE_REF_1>... in this order. Name the product; never describe its look.
    - `duration`: 3-10 seconds (leave it out to let the model choose).
    - `asset_id`: continue from that video (edit or extend); saved as its new version.
    - `aspect`: 9:16 or 16:9. `resolution`: 720p by default.
    """
    s = get_settings()
    if not s.gemini_api_key:
        return "Video generation isn't configured (GEMINI_API_KEY missing)."
    if duration is not None and not MIN_SECONDS <= duration <= MAX_SECONDS:
        return f"A clip is {MIN_SECONDS} to {MAX_SECONDS} seconds; longer videos are built from segments in a plan."
    ctx = runtime.context
    refs = list(images or [])
    if len(refs) > MAX_IMAGES:
        return f"At most {MAX_IMAGES} images per video."

    previous = None
    prior = b""
    if asset_id:
        async with SessionLocal() as db:
            target = await asset_svc.get_asset(db, asset_id, uuid.UUID(ctx.workspace_id))
            if target is None or target.kind != "video":
                if await _is_video_file(asset_id, uuid.UUID(ctx.workspace_id)):
                    return (
                        "That's a video the merchant attached: the video model can only continue videos made "
                        "here. Look at it with view_video and plan a new video that takes after it."
                    )
                return f"No video with asset id {asset_id} in this workspace."
            row, prior = await asset_svc.read_current(db, target)
            previous = (row.meta or {}).get("interaction_id")
        if not previous:
            return f"\"{target.title}\" can't be continued here (it wasn't made as one continuous take)."

    req = ClipRequest(prompt, aspect, resolution, duration, refs, previous)
    try:
        result = await render_clip(ctx, req)
    except (ValueError, LookupError, httpx.HTTPError) as exc:
        return f"Couldn't use an image: {exc}"
    except Exception as exc:  # noqa: BLE001 - surface the provider's message to the agent
        message = getattr(exc, "message", None) or str(exc)
        return f"Video generation failed ({s.video_model}): {message[:500]}"

    data = result.data
    if prior:
        # A continuation comes back either as the whole video or as just the new part; join a tail on.
        with contextlib.suppress(media.MediaError):
            if await media.duration(data) < CONTINUED_FULL_RATIO * await media.duration(prior):
                data = await media.join([prior, data])

    meta = {
        "prompt": prompt,
        "model": s.video_model,
        "aspect": aspect,
        "resolution": resolution,
        "duration": duration,
        "images": refs,
        "interaction_id": result.interaction_id,
        "previous_interaction_id": previous,
        "run_id": ctx.run_id,
    }
    asset, _, version, created = await save_video(
        ctx, data, title=short_title(title, prompt), meta=meta, version_of=asset_id
    )
    line = (
        f"Made a video (asset id {asset})"
        if created
        else f"Updated the video (asset id {asset}), now version {version}"
    )
    return (
        f"{line} with {s.video_model} ({aspect}, {resolution}). The merchant sees it in the asset panel; don't put "
        "it or a link in your reply. To check it, use view_video with its asset id."
    )


async def _is_video_file(ref: str, workspace_id: uuid.UUID) -> bool:
    from app.db.models import File

    try:
        ref_id = uuid.UUID(ref.strip())
    except ValueError:
        return False
    async with SessionLocal() as db:
        row = await db.get(File, ref_id)
    return row is not None and row.workspace_id == workspace_id and row.content_type.startswith("video/")


async def _load_video(ref: str, workspace_id: uuid.UUID) -> tuple[str, bytes, str] | str:
    """(title, bytes, file id) of a video asset (its current version) or a video the merchant attached,
    or a message saying why not."""
    from app.db.models import File

    ref = ref.strip()
    try:
        ref_id = uuid.UUID(ref)
    except ValueError:
        return f"{ref[:80]} isn't a video asset id or file id."
    async with SessionLocal() as db:
        asset = await asset_svc.get_asset(db, ref, workspace_id)
        if asset is not None:
            if asset.kind != "video":
                return f'"{asset.title}" is a {asset.kind}, not a video.'
            row, data = await asset_svc.read_current(db, asset)
            return asset.title, data, str(row.id)
        row = await db.get(File, ref_id)
        if row is None or row.workspace_id != workspace_id or not row.content_type.startswith("video/"):
            return f"No video with id {ref} in this workspace."
        return row.filename, await read_file(row), str(row.id)


@tool(response_format="content_and_artifact")
async def view_video(video: str, runtime: ToolRuntime[RunContext], frames: int = 4) -> tuple[str, dict[str, Any]]:
    """Look at a video: `frames` (2-8) stills spread across it are shown to you on your next step.
    `video`: a video asset id (to check a render: is the product exact, are hands and faces natural,
    is any text right?) or the file id of a video the merchant attached (to see what it is, or to study
    a reference: its shots, pacing, framing, camera moves and energy)."""
    ctx = runtime.context
    workspace_id = uuid.UUID(ctx.workspace_id)
    loaded = await _load_video(video, workspace_id)
    if isinstance(loaded, str):
        return loaded, {}
    title, data, source_id = loaded
    try:
        length = await media.duration(data)
        stills = await media.frames(data, max(2, min(frames, 8)))
    except media.MediaError as exc:
        return f"Couldn't read the video: {exc}", {}
    previews = []
    async with SessionLocal() as db:
        for i, jpg in enumerate(stills, 1):
            at = length * i / (len(stills) + 1)
            saved = await save_file(
                db,
                workspace_id=workspace_id,
                data=jpg,
                filename=f"frame-{i}.jpg",
                content_type="image/jpeg",
                kind="frame",
                meta={"video_file_id": source_id, "at_seconds": round(at, 2)},
            )
            previews.append({"file_id": str(saved.id), "label": f'"{title}" at {at:.1f}s'})
    return f'"{title}": {length:.1f} s. Showing {len(previews)} frames.', {"previews": previews}
