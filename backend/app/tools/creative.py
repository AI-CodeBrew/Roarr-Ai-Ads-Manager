"""`view_image`: look at images (product photos, reference ads, earlier assets) before writing a
prompt or to review them. The images are shown to the model on its next call.

There is no text-overlay tool: GPT Image renders every word in the image itself.
"""

import asyncio
import uuid
from typing import Any, Literal

import httpx
from langchain.tools import ToolRuntime
from langchain_core.tools import tool

from app.agent.context import RunContext
from app.services.imaging import image_info, load_image

PositionName = Literal[
    "top-left", "top", "top-right", "left", "center", "right", "bottom-left", "bottom", "bottom-right"
]
AspectName = Literal["1:1", "4:5", "9:16", "16:9", "2:3", "3:2", "1.91:1"]


def _user(ctx: RunContext) -> uuid.UUID | None:
    return uuid.UUID(ctx.user_id) if ctx.user_id and ctx.user_id != "None" else None


@tool(response_format="content_and_artifact")
async def view_image(images: list[str], runtime: ToolRuntime[RunContext]) -> tuple[str, dict[str, Any]]:
    """Look at up to 4 images: product photos (Shopify image URLs), a reference or competitor ad, a
    logo, or earlier assets (asset ids). You'll be shown them on your next step. Use it before
    writing prompts for a real product, and to check work. Downloaded images get a file id you can
    pass to the image tools as a product photo or style reference."""
    workspace_id = uuid.UUID(runtime.context.workspace_id)
    lines: list[str] = []
    previews: list[dict[str, str]] = []
    for i, ref in enumerate(images[:4], 1):
        try:
            img = await load_image(ref, workspace_id, keep_url_copy=True)
        except (ValueError, LookupError, httpx.HTTPError) as exc:
            lines.append(f"Image {i}: couldn't load {ref[:80]}: {exc}")
            continue
        w, h, alpha = await asyncio.to_thread(image_info, img.data)
        label = img.label if img.label and not img.label.startswith("http") else img.filename
        lines.append(
            f"Image {i}: {label}, {w}x{h}{', transparent background' if alpha else ''} (file id {img.file_id})"
        )
        previews.append({"file_id": str(img.file_id), "label": f"Image {i}: {label}"})
    return "\n".join(lines) or "No images given.", {"previews": previews}
