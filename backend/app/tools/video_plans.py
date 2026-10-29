"""Video plans: the video director plans, the merchant approves, then the video renders.

A plan is the story told as segments. Omni makes at most 10 seconds per call, so a longer video is
segments joined into one MP4:

- `chained` (default): segment 1 is generated from the images and its prompt; every later segment
  continues the previous one (`previous_interaction_id`), so the person, place, product and light carry
  over, one continuous take. A continuation comes back either as the whole video so far or as just the
  new part; a tail is joined on.
- `cuts`: segments are independent shots rendered in parallel and joined with hard cuts (the jump cuts
  of UGC, a brand montage). Continuity comes from the shared references and the prompts.

Each segment's clip is kept, so one segment can be redone: in a cut video just that shot; in a chained
video that segment and everything after it (they continue from it).

After rendering, Luna looks at frames from the finished video and reports what's wrong, if anything
(`app/services/review.py`); a video is expensive, so it isn't redone automatically.
"""

import asyncio
import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from langchain.tools import ToolRuntime
from langchain_core.tools import tool
from pydantic import BaseModel, Field

from app.agent.context import RunContext
from app.config import get_settings
from app.db.session import SessionLocal
from app.services import media, review
from app.services.files import read_file, save_file
from app.services.imaging import load_image
from app.tools.videos import (
    CONTINUED_FULL_RATIO,
    MAX_IMAGES,
    MAX_SECONDS,
    MIN_SECONDS,
    ClipRequest,
    VideoAspect,
    VideoResolution,
    render_clip,
    save_video,
)

Sequence = Literal["chained", "cuts"]
MAX_SEGMENTS = 6
PRICE_PER_SECOND_720P = 0.10  # for the estimate shown with the plan


def _namespace(ctx: RunContext) -> tuple[str, ...]:
    return ("workspaces", ctx.workspace_id, "video_plans")


class Segment(BaseModel):
    label: str = Field(description='Short name, e.g. "Hook: the 3pm slump"')
    what_happens: str = Field(description="One or two plain sentences for the merchant: what we see and hear")
    spoken: list[str] = Field(default_factory=list, description="Every spoken or voiceover line, verbatim")
    on_screen_text: list[str] = Field(default_factory=list, description="Every word shown on screen, verbatim")
    duration: int = Field(ge=MIN_SECONDS, le=MAX_SECONDS, description="Seconds, 3-10")
    prompt: str = Field(min_length=40, description="The finished Omni prompt for this segment")
    images: list[str] = Field(
        default_factory=list,
        description=f"Up to {MAX_IMAGES} images, tagged <IMAGE_REF_0>... in the prompt. In a chained video only "
        "segment 1 needs the full set; later segments may repeat the product photos.",
    )


def merchant_summary(plan_id: str, plan: dict[str, Any]) -> str:
    segments = plan["segments"]
    total = sum(s["duration"] for s in segments)
    how = "one continuous take" if plan["sequence"] == "chained" else "shots joined with cuts"
    lines = [
        f"**{plan['title']}** ({total} s, {plan['aspect']}, {how}, {plan['language']})",
        *(["", plan["notes"]] if plan.get("notes") else []),
        "",
    ]
    for i, seg in enumerate(segments, 1):
        lines.append(f"{i}. **{seg['label']}** ({seg['duration']} s): {seg['what_happens']}")
        for line in seg.get("spoken") or []:
            lines.append(f"   - Says: “{line}”")
        if seg.get("on_screen_text"):
            lines.append("   - On screen: " + " / ".join(f"“{t}”" for t in seg["on_screen_text"]))
    lines.append("")
    if plan.get("rendered", {}).get("asset_id"):
        lines.append(f"Rendered: asset {plan['rendered']['asset_id']}.")
    lines.append(f"Estimated cost: about ${total * PRICE_PER_SECOND_720P:.2f} at 720p.")
    return "\n".join(lines)


async def _get(runtime: ToolRuntime[RunContext], plan_id: str) -> dict[str, Any] | None:
    item = await runtime.store.aget(_namespace(runtime.context), plan_id.strip())
    return dict(item.value) if item else None


@tool
async def save_video_plan(
    title: str,
    segments: list[Segment],
    runtime: ToolRuntime[RunContext],
    sequence: Sequence = "chained",
    aspect: VideoAspect = "9:16",
    resolution: VideoResolution = "720p",
    language: str = "English",
    notes: str = "",
    plan_id: str | None = None,
) -> str:
    """Save a video plan for the merchant to approve before anything renders. Returns the plan id and
    the summary to show them (what happens, every spoken line and on-screen word, lengths; never the
    prompts).

    - `segments`: 1-6, each 3-10 s with its finished prompt. The total is the video's length.
    - `sequence`: "chained" (each segment continues the previous one: one continuous take) or "cuts"
      (independent shots joined with hard cuts: UGC jump cuts, montages).
    - `notes`: the story in a line, and anything the merchant should decide.
    - `plan_id`: revise that plan instead of creating a new one.
    """
    if not 1 <= len(segments) <= MAX_SEGMENTS:
        return f"A plan has 1 to {MAX_SEGMENTS} segments."
    for i, seg in enumerate(segments, 1):
        if len(seg.images) > MAX_IMAGES:
            return f"Segment {i}: at most {MAX_IMAGES} images."
    if sequence == "chained" and not segments[0].prompt.strip():
        return "Segment 1 needs a prompt."
    ctx = runtime.context
    existing = await _get(runtime, plan_id) if plan_id else None
    if plan_id and existing is None:
        return f"No video plan {plan_id} in this workspace."
    pid = plan_id.strip() if plan_id else f"vplan_{uuid.uuid4().hex[:8]}"
    now = datetime.now(UTC).isoformat()
    plan = {
        "title": title.strip() or "Video plan",
        "segments": [s.model_dump() for s in segments],
        "sequence": sequence,
        "aspect": aspect,
        "resolution": resolution,
        "language": language.strip() or "English",
        "notes": notes.strip(),
        "conversation_id": ctx.conversation_id,
        "created_at": (existing or {}).get("created_at", now),
        "updated_at": now,
        # Renders stay with the plan: a revised plan re-renders as a new version of the same video, and
        # the kept segment clips let it re-render only from the segment that changed.
        "rendered": dict((existing or {}).get("rendered") or {}),
    }
    await runtime.store.aput(_namespace(ctx), pid, plan)
    verb = "Updated" if existing else "Saved"
    return (
        f"{verb} video plan {pid}. Nothing is rendered yet. Show the merchant this plan and ask whether to "
        f"render it (render_video_plan with plan_id {pid}):\n\n{merchant_summary(pid, plan)}"
    )


@tool
async def get_video_plan(plan_id: str, runtime: ToolRuntime[RunContext]) -> str:
    """Read a video plan in full, prompts included, e.g. to revise it."""
    plan = await _get(runtime, plan_id)
    if plan is None:
        return f"No video plan {plan_id} in this workspace."
    parts = [merchant_summary(plan_id, plan), "", f"resolution: {plan['resolution']}"]
    for i, seg in enumerate(plan["segments"], 1):
        parts += ["", f"## Segment {i}: {seg['label']} ({seg['duration']} s)", f"images: {seg['images'] or 'none'}"]
        parts.append(f"prompt: {seg['prompt']}")
    return "\n".join(parts)


async def _segment_bytes(file_id: str) -> bytes:
    from app.db.models import File

    async with SessionLocal() as db:
        row = await db.get(File, uuid.UUID(file_id))
        if row is None:
            raise LookupError(f"segment file {file_id} is missing")
        return await read_file(row)


async def _keep(ctx: RunContext, data: bytes, plan_id: str, index: int) -> str:
    async with SessionLocal() as db:
        row = await save_file(
            db,
            workspace_id=uuid.UUID(ctx.workspace_id),
            conversation_id=uuid.UUID(ctx.conversation_id),
            data=data,
            filename=f"{plan_id}-segment-{index}.mp4",
            content_type="video/mp4",
            kind="segment",
            meta={"plan_id": plan_id, "segment": index},
        )
    return str(row.id)


@tool
async def render_video_plan(plan_id: str, runtime: ToolRuntime[RunContext], from_segment: int | None = None) -> str:
    """Render an approved video plan. Call it only after the merchant approved the plan (or asked to
    render it). Takes a few minutes. `from_segment`: redo from that segment (1-based) after the plan was
    changed; in a chained video every later segment is redone too, in a cut video only that one."""
    s = get_settings()
    if not s.gemini_api_key:
        return "Video generation isn't configured (GEMINI_API_KEY missing)."
    plan = await _get(runtime, plan_id)
    if plan is None:
        return f"No video plan {plan_id} in this workspace."
    ctx = runtime.context
    segments = plan["segments"]
    done: list[dict[str, Any]] = list((plan.get("rendered") or {}).get("segments") or [])
    start = 1 if from_segment is None or not done else max(1, min(from_segment, len(segments)))
    if start > len(done) + 1:
        start = len(done) + 1  # can't skip segments that were never rendered
    chained = plan["sequence"] == "chained"

    def request(i: int, previous: str | None) -> ClipRequest:
        seg = segments[i - 1]
        return ClipRequest(
            prompt=seg["prompt"],
            aspect=plan["aspect"],
            resolution=plan["resolution"],
            duration=seg["duration"],
            images=seg["images"],
            previous_interaction_id=previous,
        )

    try:
        if chained:
            done = done[: start - 1]
            for i in range(start, len(segments) + 1):
                previous = done[-1]["interaction_id"] if done else None
                result = await render_clip(ctx, request(i, previous))
                done.append(
                    {
                        "interaction_id": result.interaction_id,
                        "file_id": await _keep(ctx, result.data, plan_id, i),
                        "seconds": await media.duration(result.data),
                    }
                )
            final = await _join_chain(done, segments)
        else:
            done = [*done[: len(segments)], *[{}] * (len(segments) - len(done))]
            missing = {i for i in range(1, len(segments) + 1) if not done[i - 1].get("file_id")}
            redo = sorted(missing | {start}) if from_segment else list(range(1, len(segments) + 1))
            results = await asyncio.gather(*(render_clip(ctx, request(i, None)) for i in redo), return_exceptions=True)
            failed = []
            for i, result in zip(redo, results, strict=True):
                if isinstance(result, BaseException):
                    failed.append((i, result))
                    continue
                done[i - 1] = {
                    "interaction_id": result.interaction_id,
                    "file_id": await _keep(ctx, result.data, plan_id, i),
                    "seconds": await media.duration(result.data),
                }
            if failed:
                plan["rendered"] = {**(plan.get("rendered") or {}), "segments": done}
                await runtime.store.aput(_namespace(ctx), plan_id, plan)
                first, exc = failed[0]
                message = getattr(exc, "message", None) or str(exc)
                return (
                    f"Segment{'s' if len(failed) > 1 else ''} {', '.join(str(i) for i, _ in failed)} failed: "
                    f"{message[:500]}. The other segments are kept; call render_video_plan again with "
                    f"from_segment={first} to render the missing ones."
                )
            final = await media.join([await _segment_bytes(d["file_id"]) for d in done])
    except Exception as exc:  # noqa: BLE001 - report which part failed; finished segments are kept
        plan["rendered"] = {**(plan.get("rendered") or {}), "segments": done}
        await runtime.store.aput(_namespace(ctx), plan_id, plan)
        message = getattr(exc, "message", None) or str(exc)
        return (
            f"Rendering stopped at segment {len(done) + 1}: {message[:500]}. The segments before it are kept; "
            f"call render_video_plan again with from_segment={len(done) + 1} to carry on."
        )

    length = await media.duration(final)
    meta = {
        "plan_id": plan_id,
        "model": s.video_model,
        "aspect": plan["aspect"],
        "resolution": plan["resolution"],
        "prompt": " / ".join(seg["prompt"] for seg in segments),
        # Only a chained video is one take the model can continue; a cut video is edited per segment.
        "interaction_id": done[-1]["interaction_id"] if chained else None,
        "segments": done,
        "run_id": ctx.run_id,
    }
    asset_id, _, version, created = await save_video(
        ctx, final, title=plan["title"], meta=meta, version_of=(plan.get("rendered") or {}).get("asset_id")
    )
    plan["rendered"] = {"asset_id": asset_id, "segments": done}
    await runtime.store.aput(_namespace(ctx), plan_id, plan)

    verdict = await _review(ctx, plan, final)
    head = (
        f"Rendered plan {plan_id}: a {length:.1f} s video (asset id {asset_id}"
        + ("" if created else f", version {version}")
        + f") from {len(segments)} segment{'s' if len(segments) != 1 else ''} with {s.video_model}."
    )
    check = (
        ""
        if verdict is None
        else "Quality check: looks right."
        if verdict.passed
        else "Quality check found: " + "; ".join(verdict.problems) + f". Suggested fix: {verdict.fix}"
    )
    return "\n".join(
        part
        for part in (
            head,
            check,
            "The merchant sees it in the asset panel; don't put it or a link in your reply. Tell them anything "
            "the quality check found and offer to fix it (revise the plan, then render from that segment).",
        )
        if part
    )


async def _join_chain(done: list[dict[str, Any]], segments: list[dict[str, Any]]) -> bytes:
    """The finished chained video: each continuation is either the whole video so far or a tail."""
    video = await _segment_bytes(done[0]["file_id"])
    expected = float(segments[0]["duration"])
    for i, part in enumerate(done[1:], 2):
        expected += segments[i - 1]["duration"]
        clip = await _segment_bytes(part["file_id"])
        video = clip if part["seconds"] >= CONTINUED_FULL_RATIO * expected else await media.join([video, clip])
    return video


async def _review(ctx: RunContext, plan: dict[str, Any], video: bytes) -> review.Verdict | None:
    if not review.enabled():
        return None
    try:
        frames = await media.frames(video, 6)
        photos = []
        for ref in (plan["segments"][0].get("images") or [])[:3]:
            try:
                photos.append((await load_image(ref, uuid.UUID(ctx.workspace_id))).data)
            except Exception:  # noqa: BLE001 - review with what loads
                continue
        words = [w for seg in plan["segments"] for w in seg.get("on_screen_text") or []]
        brief = plan.get("notes") or " ".join(seg["what_happens"] for seg in plan["segments"])
        return await review.review(kind="video", rendered=frames, product_photos=photos, words=words, brief=brief)
    except Exception:  # noqa: BLE001 - never fail a finished render over its review
        return None
