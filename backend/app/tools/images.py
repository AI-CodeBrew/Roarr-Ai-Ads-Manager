"""Rendering images with OpenAI's GPT Image model, following e-com-world's render contract.

The image director writes the prompt; this module attaches the right images in a fixed order and
pins what the model must keep exact:

    edit source -> anchor -> product photos -> style references -> brand logo (always last)

Every render gets a short map of what each attached image is, the product-fidelity sentence when
product photos are attached, the logo sentence when the logo is attached, the "change only what
is described" sentence for edits, and a ban on broken poses, unless the prompt already says so.
A logo with a transparent background is flattened onto a contrasting colour first (models drop
alpha, so a dark logo would arrive black-on-black).

Every image is an asset: it opens in the asset panel next to the chat, never inline. The tool
returns previews as its artifact; `PreviewMiddleware` shows them to the model on its next call.
"""

import asyncio
import base64
import contextlib
import uuid
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx
from langchain.tools import ToolRuntime
from langchain_core.callbacks import adispatch_custom_event
from langchain_core.tools import tool

from app.agent.context import RunContext
from app.config import get_settings
from app.db.session import SessionLocal
from app.services import assets as asset_svc
from app.services.imaging import LoadedImage, flatten_transparency, load_image, size_for

# USD per 1M tokens (gpt-image-2.5 list prices). Cost estimate only.
PRICES = {"text_input": 5.0, "image_input": 8.0, "image_output": 30.0}
MAX_PRODUCT_IMAGES = 5
MAX_STYLE_IMAGES = 4

Aspect = Literal["1:1", "4:5", "9:16", "16:9", "2:3", "3:2", "1.91:1"]
Quality = Literal["low", "medium", "high", "auto"]

PRODUCT_FIDELITY = (
    "Reproduce the product with pixel-perfect fidelity to the attached product reference images. "
    "Do not alter its appearance, color, print, fabric, silhouette, labels, or packaging."
)
LOGO_FIDELITY = (
    "The last attached image is the brand logo; place it as directed, preserving its exact shape and "
    "colors, no distortion or recolor. Do not redraw, restyle, or approximate it."
)
EDIT_PRESERVE = (
    "Change only what is described. Keep everything else in the image exactly as it is: layout, all "
    "other text, logo, product, colours, and lighting."
)
POSE_BAN = "Do not render unnatural body poses, broken joints, or impossible limb placement."

ROLE_LINES = {
    "edit": "the image to edit.",
    "anchor": "an earlier frame of this set; follow the prompt on what to keep from it.",
    "product": (
        "the product photos: reproduce the product exactly as shown. If a person appears in them, never "
        "copy that person."
    ),
    "style": (
        "style or layout references for look, light and composition only; never copy their product, "
        "words, logos or people."
    ),
    "logo": "the brand logo.",
}
ROLE_ORDER = ("edit", "anchor", "product", "style", "logo")


def image_cost(usage: Any) -> float:
    if usage is None:
        return 0.0
    u = usage if isinstance(usage, dict) else usage.model_dump()
    details = u.get("input_tokens_details") or {}
    text_in = details.get("text_tokens", u.get("input_tokens", 0) - details.get("image_tokens", 0))
    image_in = details.get("image_tokens", 0)
    out = u.get("output_tokens", 0)
    return (text_in * PRICES["text_input"] + image_in * PRICES["image_input"] + out * PRICES["image_output"]) / 1e6


async def call_openai(
    *,
    prompt: str,
    size: str,
    quality: str,
    background: str,
    n: int,
    references: list[tuple[str, bytes, str]],
    model: str | None = None,
) -> Any:
    """One call to the Images API. Separate so tests can replace it."""
    from openai import AsyncOpenAI

    s = get_settings()
    model = model or s.image_model
    client = AsyncOpenAI(api_key=s.openai_api_key, timeout=300)
    common: dict[str, Any] = {
        "model": model,
        "prompt": prompt,
        "size": size,
        "quality": quality,
        "background": background,
        "n": n,
        "output_format": "png",
    }
    if references:
        # gpt-image-2 and later always edit at high fidelity and reject `input_fidelity`; only 1.x takes it.
        extra = {"input_fidelity": "high"} if model.startswith("gpt-image-1") else {}
        return await client.images.edit(image=references, **extra, **common)
    return await client.images.generate(**common)


def _user(ctx: RunContext) -> uuid.UUID | None:
    return uuid.UUID(ctx.user_id) if ctx.user_id and ctx.user_id != "None" else None


def _positions(positions: list[int]) -> str:
    if len(positions) == 1:
        return f"Image {positions[0]} is"
    if positions == list(range(positions[0], positions[-1] + 1)):
        return f"Images {positions[0]}-{positions[-1]} are"
    return f"Images {', '.join(map(str, positions))} are"


def reference_map(roles: list[str]) -> str:
    """'Attached images, in order: Image 1 is ...' for the roles attached."""
    found: dict[str, list[int]] = {}
    for i, role in enumerate(roles, 1):
        found.setdefault(role, []).append(i)
    parts = ["Attached images, in order:"]
    parts += [f"{_positions(found[r])} {ROLE_LINES[r]}" for r in ROLE_ORDER if r in found]
    return " ".join(parts)


def with_fidelity(prompt: str, roles: list[str]) -> str:
    """The render prompt: the image director's prompt plus the pins it didn't already state."""
    text = prompt.strip()
    low = text.lower()
    extras: list[str] = []
    if roles and "attached images, in order" not in low:
        extras.append(reference_map(roles))
    if "product" in roles and "pixel-perfect fidelity" not in low:
        extras.append(PRODUCT_FIDELITY)
    if roles and roles[-1] == "logo" and "last attached image is the brand logo" not in low:
        extras.append(LOGO_FIDELITY)
    if "edit" in roles and "change only what is described" not in low:
        extras.append(EDIT_PRESERVE)
    if "unnatural body pose" not in low:
        extras.append(POSE_BAN)
    return f"{text}\n\n{' '.join(extras)}" if extras else text


@dataclass
class RenderRequest:
    prompt: str
    title: str
    aspect: str = "1:1"
    size: str | None = None
    quality: str = ""  # "" = IMAGE_QUALITY
    background: str = "auto"
    n: int = 1
    product_images: list[str] = field(default_factory=list)
    style_images: list[str] = field(default_factory=list)
    anchor: str | None = None
    logo: str | None = None
    edit_asset_id: str | None = None  # edit this image asset: attached first, saved as its new version
    version_of: str | None = None  # save as a new version of this asset (re-rendering a planned image)
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class RenderResult:
    ok: bool
    message: str = ""
    lines: list[str] = field(default_factory=list)
    previews: list[dict[str, str]] = field(default_factory=list)
    assets: list[dict[str, str]] = field(default_factory=list)  # [{asset_id, file_id, title}]


async def _logo_image(ref: str, workspace_id: uuid.UUID) -> LoadedImage:
    img = await load_image(ref, workspace_id)
    if "svg" in img.content_type:
        raise ValueError("the logo is an SVG; use a PNG or JPG of it")
    flat = await asyncio.to_thread(flatten_transparency, img.data)
    if flat is not None:
        img = LoadedImage(flat, "image/png", "logo.png", img.file_id, img.label)
    return img


async def _is_image_file(ref: str, workspace_id: uuid.UUID) -> bool:
    from app.db.models import File

    try:
        ref_id = uuid.UUID(ref.strip())
    except ValueError:
        return False
    async with SessionLocal() as db:
        row = await db.get(File, ref_id)
    return row is not None and row.workspace_id == workspace_id and row.content_type.startswith("image/")


async def render(ctx: RunContext, req: RenderRequest) -> RenderResult:
    """Attach references in the contract order, call the model, save the results as assets."""
    s = get_settings()
    workspace_id = uuid.UUID(ctx.workspace_id)
    model = s.image_model
    quality = req.quality or s.image_quality
    try:
        api_size = size_for(req.aspect, model, req.size)
    except ValueError as exc:
        return RenderResult(False, f"Can't use that size: {exc}")

    target = None  # the asset the result is saved into as a new version
    target_id = req.edit_asset_id or req.version_of
    if target_id:
        async with SessionLocal() as db:
            target = await asset_svc.get_asset(db, target_id, workspace_id)
        if target is None or target.kind != "image":
            target = None
            # A photo the merchant attached (a file, not an asset): edit it into a new image.
            if not (req.edit_asset_id and not req.version_of and await _is_image_file(req.edit_asset_id, workspace_id)):
                return RenderResult(False, f"No image with asset id {target_id} in this workspace.")

    if len(req.product_images) > MAX_PRODUCT_IMAGES:
        return RenderResult(False, f"At most {MAX_PRODUCT_IMAGES} product photos per image.")
    if len(req.style_images) > MAX_STYLE_IMAGES:
        return RenderResult(False, f"At most {MAX_STYLE_IMAGES} style references per image.")
    wanted: list[tuple[str, str]] = []
    if req.edit_asset_id:
        wanted.append(("edit", req.edit_asset_id))
    if req.anchor:
        wanted.append(("anchor", req.anchor))
    wanted += [("product", r) for r in req.product_images]
    wanted += [("style", r) for r in req.style_images]
    roles: list[str] = []
    references: list[tuple[str, bytes, str]] = []
    try:
        for role, ref in wanted:
            img = await load_image(ref, workspace_id)
            references.append((f"{role}-{len(references) + 1}-{img.filename}", img.data, img.content_type))
            roles.append(role)
        if req.logo:
            img = await _logo_image(req.logo, workspace_id)
            references.append((f"logo-{len(references) + 1}.png", img.data, img.content_type))
            roles.append("logo")
    except (ValueError, LookupError, httpx.HTTPError) as exc:
        return RenderResult(False, f"Couldn't use a reference image: {exc}")

    prompt = with_fidelity(req.prompt, roles)
    n = 1 if target is not None else max(1, min(req.n, 4))
    try:
        result = await call_openai(
            prompt=prompt,
            size=api_size,
            quality=quality,
            background=req.background,
            n=n,
            references=references,
            model=model,
        )
    except Exception as exc:  # noqa: BLE001 - surface the provider's message to the agent
        message = getattr(exc, "message", None) or str(exc)
        return RenderResult(False, f"Image generation failed ({model}): {message[:500]}")

    cost = image_cost(getattr(result, "usage", None))
    if cost:
        with contextlib.suppress(RuntimeError):
            await adispatch_custom_event("roarr_cost", {"usd": cost, "source": "openai-image"})
    images = [
        base64.b64decode(item.b64_json)
        for item in getattr(result, "data", None) or []
        if getattr(item, "b64_json", None)
    ]
    if not images:
        return RenderResult(False, "Image generation returned no images.")

    meta = {
        "prompt": req.prompt,
        "model": model,
        "size": api_size,
        "aspect": req.aspect,
        "quality": quality,
        "background": req.background,
        "references": [{"role": r, "ref": ref} for (r, ref) in wanted]
        + ([{"role": "logo", "ref": req.logo}] if req.logo else []),
        "run_id": ctx.run_id,
        **req.meta,
    }
    name = " ".join((req.title or req.prompt).split())
    name = name if len(name) <= 60 else name[:57].rstrip() + "…"
    out = RenderResult(True)
    async with SessionLocal() as db:
        if target is not None:
            asset = await asset_svc.get_asset(db, str(target.id), workspace_id)
            assert asset is not None
            file = await asset_svc.add_version(
                db, asset, data=images[0], content_type="image/png", created_by=_user(ctx), title=None, meta=meta
            )
            await asset_svc.announce(asset, file, created=False)
            out.lines.append(f'- "{asset.title}" (asset id {asset.id}), now version {file.version}')
            out.previews.append({"file_id": str(file.id), "label": f'"{asset.title}" v{file.version}'})
            out.assets.append({"asset_id": str(asset.id), "file_id": str(file.id), "title": asset.title})
        else:
            for i, data in enumerate(images):
                label = name if len(images) == 1 else f"{name} ({i + 1})"
                asset, file = await asset_svc.create_asset(
                    db,
                    workspace_id=workspace_id,
                    conversation_id=uuid.UUID(ctx.conversation_id),
                    created_by=_user(ctx),
                    kind="image",
                    title=label,
                    data=data,
                    content_type="image/png",
                    meta=meta,
                )
                await asset_svc.announce(asset, file, created=True)
                out.lines.append(f'- "{asset.title}" (asset id {asset.id})')
                out.previews.append({"file_id": str(file.id), "label": f'"{asset.title}" (asset id {asset.id})'})
                out.assets.append({"asset_id": str(asset.id), "file_id": str(file.id), "title": asset.title})
    out.message = f"{model}, {api_size}, {quality} quality"
    return out


PANEL_NOTE = "The merchant sees them in the asset panel next to the chat; don't put images or links in your reply."


@tool(response_format="content_and_artifact")
async def generate_image(
    prompt: str,
    runtime: ToolRuntime[RunContext],
    title: str = "",
    aspect: Aspect = "1:1",
    size: str | None = None,
    quality: Quality | None = None,
    background: Literal["auto", "transparent", "opaque"] = "auto",
    n: int = 1,
    product_images: list[str] | None = None,
    style_images: list[str] | None = None,
    anchor_image: str | None = None,
    logo: str | None = None,
    asset_id: str | None = None,
) -> tuple[str, dict[str, Any]]:
    """Render one image now with GPT Image. New creatives go through a plan instead
    (`save_image_plan`, then `render_image_plan` once the merchant approves); use this for edits to
    an existing image (`asset_id`) and when the merchant asked for an image without a plan.

    - `prompt`: the finished prompt (see the art-direction skill). Refer to images by role ("the
      attached product image", "the attached style reference", "the last attached image is the brand
      logo"). The tool adds a map of the attached images and the fidelity sentences.
    - `asset_id`: edit that image. It's attached first and the result is saved as its new version;
      describe only the change. It can also be the file id of a photo the merchant attached: the
      edit is saved as a new image.
    - `product_images`: up to 5 photos of the product (Shopify image URLs, asset ids or file ids),
      every distinct angle. Never describe the product's look in the prompt.
    - `style_images`: up to 4 references for look or layout (an ad to recreate, a mood image).
    - `anchor_image`: an earlier frame of the same set to keep consistent with; attached before the
      product photos.
    - `logo`: the brand logo (URL or id) when the image should carry it; attached last.
    - `aspect`: 1:1, 4:5 feed, 9:16 stories, 16:9 or 1.91:1 landscape, 2:3, 3:2; or a custom `size`
      like "1088x1360" (multiples of 16). `quality` defaults to medium. `n` = 1-4 variations.
    """
    s = get_settings()
    if not s.openai_api_key:
        return "Image generation isn't configured (OPENAI_API_KEY missing).", {}
    result = await render(
        runtime.context,
        RenderRequest(
            prompt=prompt,
            title=title,
            aspect=aspect,
            size=size,
            quality=quality or "",
            background=background,
            n=n,
            product_images=list(product_images or []),
            style_images=list(style_images or []),
            anchor=anchor_image,
            logo=logo,
            edit_asset_id=asset_id,
        ),
    )
    if not result.ok:
        return result.message, {}
    verb = (
        "Edited the image" if asset_id else f"Generated {len(result.lines)} image{'s' if len(result.lines) > 1 else ''}"
    )
    text = "\n".join([f"{verb} ({result.message}):", *result.lines, PANEL_NOTE])
    return text, {"previews": result.previews}
