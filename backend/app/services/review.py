"""Luna's quality check of a render: one vision call that compares what came out with what was
planned, before the merchant sees it.

It checks what generators most often get wrong (from e-com-world and the video-testing pipeline):
the product drifting from its real photos, misspelled or extra words, broken anatomy (a third hand,
fused fingers, a selfie arm), and the AI look (plastic skin, warped objects, fake UI or watermarks).
For video it looks at frames spread across the clip, so it also checks that the person and product
stay the same.

Returns a verdict with a one-line fix to add to the prompt, or None when reviewing isn't possible
(no key, the offline demo, an error): a review never blocks a render.
"""

import asyncio
import base64
import logging
from typing import Literal

from langchain_core.messages import HumanMessage
from pydantic import BaseModel, Field

from app.agent.catalog import BY_PROVIDER, api_key, provider_of
from app.config import get_settings
from app.services.imaging import preview_jpeg

log = logging.getLogger(__name__)


class Verdict(BaseModel):
    passed: bool = Field(description="True if the merchant could use it as is")
    problems: list[str] = Field(default_factory=list, description="Each problem in a few words; empty if passed")
    fix: str = Field("", description="One or two sentences to add to the prompt to fix the problems")


CHECKS = """Check, in this order, and be strict about the first three:
1. Product: does it match the real product photos (shape, colours, label text, logo, proportions)? A redrawn,
   restyled or invented product fails.
2. Words: every word that appears must be one of the planned words, spelled exactly; no other text, no
   gibberish lettering, no watermark, no fake app interface. If no words were planned, any text fails.
3. People: every person is anatomically possible (two arms, at most two hands, each attached at a wrist, five
   fingers, no fused or extra fingers, no third hand, no arm reaching at the lens), with a natural face.
4. Realism: no plastic or airbrushed skin, warped or melting objects, impossible physics, or a generic stock
   look; light and shadows agree.
Small artistic choices are not problems. Only fail what a merchant would refuse to post."""


def enabled() -> bool:
    s = get_settings()
    provider = BY_PROVIDER.get(provider_of(s.director_model))
    return s.review_renders and provider is not None and api_key(provider, s) is not None


def _block(data: bytes) -> dict:
    return {"type": "image", "base64": base64.b64encode(data).decode(), "mime_type": "image/jpeg"}


async def review(
    *,
    kind: Literal["image", "video"],
    rendered: list[bytes],
    product_photos: list[bytes],
    words: list[str],
    brief: str,
) -> Verdict | None:
    if not enabled() or not rendered:
        return None
    from app.agent.models import make_model

    s = get_settings()
    try:
        shots = [await asyncio.to_thread(preview_jpeg, d, 1024) for d in rendered]
        photos = [await asyncio.to_thread(preview_jpeg, d, 768) for d in product_photos[:3]]
        what = "an image" if kind == "image" else f"a video ({len(shots)} frames spread across it, in order)"
        planned = "; ".join(f"“{w}”" for w in words) if words else "none: the image should carry no text"
        text = (
            f"You're checking {what} made for a merchant before they see it.\n"
            f"What it should be: {brief.strip()[:1500]}\n"
            f"Planned on-screen words: {planned}\n\n{CHECKS}"
            + ("\nAcross frames: the same person, product and place throughout." if kind == "video" else "")
            + "\n\nThe rendered "
            + ("image" if kind == "image" else "frames")
            + " come first"
            + (", then the real product photos." if photos else ".")
        )
        content: list = [{"type": "text", "text": text}, *map(_block, shots), *map(_block, photos)]
        model = make_model(s.director_model, reasoning_effort="low").with_structured_output(Verdict)
        verdict = await model.ainvoke([HumanMessage(content=content)])
        return verdict if isinstance(verdict, Verdict) else Verdict.model_validate(verdict)
    except Exception:  # noqa: BLE001 - a review must never block a render
        log.warning("render review failed", exc_info=True)
        return None
