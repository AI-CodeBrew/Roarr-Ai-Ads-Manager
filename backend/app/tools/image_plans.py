"""Image plans: the image director plans, the merchant approves, then the images render.

`save_image_plan` stores a plan (one prompt per image plus what the merchant needs to judge it:
the concept, the exact on-image words, the aspect, whether the logo is used) in the workspace's
LangGraph store and returns a summary to show the merchant. Nothing renders until they approve;
then `render_image_plan` renders it.

Sets render the way e-com-world's planner pipeline does:
- `independent`: every image on its own (in parallel).
- `anchor`: image 1 first; it's attached to the others so the person and world stay the same
  (product shoots, sequential carousels, multi-frame Stories).
- `aesthetic`: image 1 first; it's attached to the others for its look only, each card showing
  a different product (catalog carousels).

Re-rendering an image that was already rendered saves it as a new version of the same asset.
"""

import asyncio
import contextlib
import uuid
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any, Literal

from langchain.tools import ToolRuntime
from langchain_core.tools import tool
from pydantic import BaseModel, Field

from app.agent.context import RunContext
from app.config import get_settings
from app.services import review
from app.services.imaging import load_image
from app.tools.images import MAX_PRODUCT_IMAGES, MAX_STYLE_IMAGES, PANEL_NOTE, Aspect, RenderRequest, render

Sequence = Literal["independent", "anchor", "aesthetic"]


def _namespace(ctx: RunContext) -> tuple[str, ...]:
    return ("workspaces", ctx.workspace_id, "image_plans")


class PlannedImage(BaseModel):
    label: str = Field(description='Short name, becomes the asset title, e.g. "Eid offer · feed 4:5"')
    concept: str = Field(description="One or two plain sentences for the merchant: what the image shows and why")
    on_image_text: list[str] = Field(
        default_factory=list, description="Every word that will appear in the image, exactly as in the prompt"
    )
    prompt: str = Field(min_length=40, description="The finished prompt for the image model")
    aspect: Aspect = "4:5"
    product_images: list[str] = Field(
        default_factory=list, description=f"Up to {MAX_PRODUCT_IMAGES} product photos (URLs or ids), distinct angles"
    )
    style_images: list[str] = Field(
        default_factory=list, description=f"Up to {MAX_STYLE_IMAGES} style or layout references"
    )
    use_logo: bool = Field(False, description="Attach the plan's logo (last) to this image")


def _check(images: list[PlannedImage], sequence: Sequence, logo: str | None) -> str | None:
    if sequence != "independent" and len(images) < 2:
        return f"A '{sequence}' set needs at least 2 images."
    for i, im in enumerate(images, 1):
        if len(im.product_images) > MAX_PRODUCT_IMAGES:
            return f"Image {i}: at most {MAX_PRODUCT_IMAGES} product photos."
        if len(im.style_images) > MAX_STYLE_IMAGES:
            return f"Image {i}: at most {MAX_STYLE_IMAGES} style references."
        if im.use_logo and not logo:
            return f"Image {i} uses the logo, but the plan has no `logo`."
    return None


def merchant_summary(plan_id: str, plan: dict[str, Any]) -> str:
    """The plan as the merchant should see it: no prompts, just what to judge."""
    images = plan["images"]
    lines = [f"**{plan['title']}** ({len(images)} image{'s' if len(images) != 1 else ''})"]
    if plan.get("notes"):
        lines += ["", plan["notes"]]
    lines.append("")
    rendered = plan.get("rendered") or {}
    for i, im in enumerate(images, 1):
        bits = [f"{i}. **{im['label']}** ({im['aspect']}): {im['concept']}"]
        if im.get("on_image_text"):
            bits.append("   - Words: " + " / ".join(f"“{t}”" for t in im["on_image_text"]))
        else:
            bits.append("   - Words: none")
        if im.get("use_logo"):
            bits.append("   - Logo: yes")
        if str(i) in rendered:
            bits.append(f"   - Rendered: asset {rendered[str(i)]['asset_id']}")
        lines += bits
    if plan.get("sequence") in ("anchor", "aesthetic"):
        lines.append("")
    if plan.get("sequence") == "anchor":
        lines.append("Image 1 is rendered first and the others are matched to it (same person and setting).")
    elif plan.get("sequence") == "aesthetic":
        lines.append("Image 1 is rendered first and sets the look for the others.")
    return "\n".join(lines)


async def _get(runtime: ToolRuntime[RunContext], plan_id: str) -> dict[str, Any] | None:
    item = await runtime.store.aget(_namespace(runtime.context), plan_id.strip())
    return dict(item.value) if item else None


@tool
async def save_image_plan(
    title: str,
    images: list[PlannedImage],
    runtime: ToolRuntime[RunContext],
    sequence: Sequence = "independent",
    logo: str | None = None,
    notes: str = "",
    plan_id: str | None = None,
) -> str:
    """Save an image plan for the merchant to approve before anything renders. Returns the plan id
    and the summary to show them (concepts, exact words, aspects; never the prompts).

    - `images`: 1-8 planned images, each with its finished prompt and its own references.
    - `sequence`: "independent", "anchor" (image 1 is rendered first and attached to the rest so
      the person and world stay the same: product shoots, sequential carousels, multi-frame
      Stories) or "aesthetic" (image 1 sets the look for the rest; each shows a different
      product: catalog carousels). In those sets, the prompts for images 2+ must say how to use
      "the first attached image".
    - `logo`: the brand logo (URL or id) for images with `use_logo`.
    - `plan_id`: revise that plan instead of creating a new one.
    """
    if not 1 <= len(images) <= 8:
        return "A plan has 1 to 8 images."
    problem = _check(images, sequence, logo)
    if problem:
        return problem
    ctx = runtime.context
    now = datetime.now(UTC).isoformat()
    existing = await _get(runtime, plan_id) if plan_id else None
    if plan_id and existing is None:
        return f"No image plan {plan_id} in this workspace."
    pid = plan_id.strip() if plan_id else f"plan_{uuid.uuid4().hex[:8]}"
    plan = {
        "title": title.strip() or "Image plan",
        "images": [im.model_dump() for im in images],
        "sequence": sequence,
        "logo": logo,
        "notes": notes.strip(),
        "conversation_id": ctx.conversation_id,
        "created_at": (existing or {}).get("created_at", now),
        "updated_at": now,
        # Keep earlier renders only where the image is still there; they're re-rendered as new versions.
        "rendered": {k: v for k, v in ((existing or {}).get("rendered") or {}).items() if int(k) <= len(images)},
    }
    await runtime.store.aput(_namespace(ctx), pid, plan)
    verb = "Updated" if existing else "Saved"
    return (
        f"{verb} image plan {pid}. Nothing is rendered yet. Show the merchant this plan and ask whether to "
        f"render it (render_image_plan with plan_id {pid}):\n\n{merchant_summary(pid, plan)}"
    )


@tool
async def get_image_plan(plan_id: str, runtime: ToolRuntime[RunContext]) -> str:
    """Read an image plan in full, prompts included, e.g. to revise it."""
    plan = await _get(runtime, plan_id)
    if plan is None:
        return f"No image plan {plan_id} in this workspace."
    parts = [merchant_summary(plan_id, plan), "", f"sequence: {plan['sequence']} · logo: {plan.get('logo') or 'none'}"]
    for i, im in enumerate(plan["images"], 1):
        parts += [
            "",
            f"## Image {i}: {im['label']}",
            f"aspect {im['aspect']} · use_logo {im['use_logo']}",
            f"product_images: {im['product_images'] or 'none'}",
            f"style_images: {im['style_images'] or 'none'}",
            f"prompt: {im['prompt']}",
        ]
    return "\n".join(parts)


@tool(response_format="content_and_artifact")
async def render_image_plan(
    plan_id: str, runtime: ToolRuntime[RunContext], images: list[int] | None = None
) -> tuple[str, dict[str, Any]]:
    """Render an approved image plan. Call it only after the merchant approved the plan (or asked to
    render it). `images`: render only these (1-based), e.g. [2] to redo image 2; an image that was
    already rendered is saved as a new version of the same asset."""
    if not get_settings().openai_api_key:
        return "Image generation isn't configured (OPENAI_API_KEY missing).", {}
    plan = await _get(runtime, plan_id)
    if plan is None:
        return f"No image plan {plan_id} in this workspace.", {}
    ctx = runtime.context
    planned = plan["images"]
    wanted = sorted({i for i in (images or range(1, len(planned) + 1)) if 1 <= i <= len(planned)})
    if not wanted:
        return f"Plan {plan_id} has images 1-{len(planned)}.", {}
    rendered: dict[str, Any] = dict(plan.get("rendered") or {})
    sequence = plan.get("sequence", "independent")

    async def one(i: int, anchor: str | None) -> tuple[int, Any]:
        im = planned[i - 1]
        req = RenderRequest(
            prompt=im["prompt"],
            title=im["label"],
            aspect=im["aspect"],
            product_images=im["product_images"],
            style_images=im["style_images"],
            anchor=anchor,
            logo=plan.get("logo") if im["use_logo"] else None,
            version_of=(rendered.get(str(i)) or {}).get("asset_id"),
            meta={"plan_id": plan_id, "plan_image": i},
        )
        result = await render(ctx, req)
        if result.ok:
            result = await _checked(ctx, req, result, im)
        return i, result

    results: dict[int, Any] = {}
    anchor_file: str | None = None
    rest = wanted
    if sequence in ("anchor", "aesthetic"):
        if 1 in wanted:
            _, first = await one(1, None)
            results[1] = first
            if not first.ok:
                return f"Image 1 failed, so the rest weren't rendered: {first.message}", {}
            anchor_file = first.assets[0]["file_id"]
            rest = [i for i in wanted if i != 1]
        elif "1" in rendered:
            anchor_file = rendered["1"]["file_id"]
        else:
            return "Render image 1 first: the other images are matched to it.", {}
    for i, res in await asyncio.gather(*(one(i, anchor_file) for i in rest)):
        results[i] = res

    lines: list[str] = []
    previews: list[dict[str, str]] = []
    failed: list[str] = []
    for i in sorted(results):
        res = results[i]
        if res.ok:
            rendered[str(i)] = res.assets[0]
            lines += res.lines
            previews += res.previews
        else:
            failed.append(f"- Image {i}: {res.message}")
    plan["rendered"] = rendered
    await runtime.store.aput(_namespace(ctx), plan_id, plan)
    head = f"Rendered {len(lines)} of {len(wanted)} image{'s' if len(wanted) != 1 else ''} from plan {plan_id}"
    detail = next((r.message for r in results.values() if r.ok), "")
    text = "\n".join(
        [f"{head}{f' ({detail})' if detail else ''}:", *lines, *(["Failed:", *failed] if failed else []), PANEL_NOTE]
    )
    return text, {"previews": previews}


async def _file_bytes(file_id: str) -> bytes:
    from app.db.models import File
    from app.db.session import SessionLocal
    from app.services.files import read_file

    async with SessionLocal() as db:
        row = await db.get(File, uuid.UUID(file_id))
        if row is None:
            raise LookupError(file_id)
        return await read_file(row)


async def _checked(ctx: RunContext, req: RenderRequest, result: Any, planned: dict[str, Any]) -> Any:
    """Luna checks the render against the product photos and the planned words; a failed image is
    redone once with the fix added to its prompt (saved as the next version of the same asset)."""
    if not review.enabled():
        return result
    try:
        image = await _file_bytes(result.assets[0]["file_id"])
        photos = []
        for ref in req.product_images[:3]:
            with contextlib.suppress(Exception):
                photos.append((await load_image(ref, uuid.UUID(ctx.workspace_id))).data)
        verdict = await review.review(
            kind="image",
            rendered=[image],
            product_photos=photos,
            words=planned.get("on_image_text") or [],
            brief=planned.get("concept") or planned["label"],
        )
    except Exception:  # noqa: BLE001 - never fail a finished render over its review
        return result
    if verdict is None or verdict.passed:
        if verdict is not None:
            result.lines[-1] += " (checked)"
        return result
    retry = replace(
        req,
        prompt=f"{req.prompt}\n\nFix: {verdict.fix}" if verdict.fix else req.prompt,
        version_of=result.assets[0]["asset_id"],
    )
    second = await render(ctx, retry)
    problems = "; ".join(verdict.problems) or "issues"
    if not second.ok:
        result.lines[-1] += f" (check found: {problems}; the redo failed: {second.message})"
        return result
    second.lines[-1] += f" (check found: {problems}; redone once with the fix)"
    return second
