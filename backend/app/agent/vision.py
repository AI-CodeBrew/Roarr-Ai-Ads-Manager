"""Let the model look at images that tools just produced or loaded.

Image tools (`generate_image`, `render_image_plan`, `view_image`) return previews in their artifact:
`{"previews": [{"file_id", "label"}]}`. When the model's next call follows those tool results, this
middleware appends a short message with small JPEG previews of them, so the agent can check its own
renders (product kept exact? text right? AI tells?) before reporting back.

The message is added to that one request only: it isn't saved to the conversation, so images
don't pile up in the context. Models without vision get nothing extra.
"""

import base64
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.services.imaging import preview_for_file

log = logging.getLogger(__name__)
MAX_PREVIEWS = 6


def fresh_previews(messages: list[Any]) -> list[dict[str, str]]:
    """Previews from the tool results since the model last spoke."""
    out: list[dict[str, str]] = []
    for m in reversed(messages):
        if isinstance(m, ToolMessage):
            art = m.artifact if isinstance(m.artifact, dict) else {}
            out[:0] = [p for p in art.get("previews") or [] if isinstance(p, dict) and p.get("file_id")]
        elif isinstance(m, AIMessage):
            break
        else:
            break
    return out[-MAX_PREVIEWS:]


class PreviewMiddleware(AgentMiddleware):
    def __init__(self, *, vision: bool, max_side: int = 768) -> None:
        """`max_side`: preview size in px. The directors get larger ones: it plans from the
        product photos, so label text and details need to be readable."""
        super().__init__()
        self.vision = vision
        self.max_side = max_side

    async def _preview_message(self, previews: list[dict[str, str]]) -> HumanMessage | None:
        blocks: list[dict[str, Any]] = [
            {
                "type": "text",
                "text": "[Previews of the images from the tool results above, shown small for you to check. "
                "Not from the merchant; they see full-size images in the asset panel.]",
            }
        ]
        for p in previews:
            try:
                jpeg = await preview_for_file(p["file_id"], self.max_side)
            except Exception:  # noqa: BLE001 - a missing preview must not break the run
                log.warning("preview failed for %s", p.get("file_id"), exc_info=True)
                jpeg = None
            if jpeg is None:
                continue
            blocks.append({"type": "text", "text": p.get("label") or "Image"})
            blocks.append({"type": "image", "base64": base64.b64encode(jpeg).decode(), "mime_type": "image/jpeg"})
        return HumanMessage(content=blocks) if len(blocks) > 1 else None  # type: ignore[arg-type]

    async def awrap_model_call(
        self, request: ModelRequest, handler: Callable[[ModelRequest], Awaitable[ModelResponse]]
    ) -> Any:
        if not self.vision:
            return await handler(request)
        previews = fresh_previews(request.messages)
        if not previews:
            return await handler(request)
        message = await self._preview_message(previews)
        if message is None:
            return await handler(request)
        return await handler(request.override(messages=[*request.messages, message]))


MAX_ATTACHMENT_IMAGES = 12


def current_attachments(messages: list[Any]) -> tuple[int, list[dict[str, Any]]]:
    """(index, attachments) of the merchant's latest message, if it came with files."""
    for i in range(len(messages) - 1, -1, -1):
        m = messages[i]
        if isinstance(m, HumanMessage):
            return i, list(m.additional_kwargs.get("kluck_attachments") or [])
    return -1, []


class AttachmentMiddleware(AgentMiddleware):
    """Show a vision model the images and video frames the merchant attached to their latest message.

    The merchant's message names each file by id (so any model can pass them to tools); this adds the
    pictures right after that message on every model call of the turn. Like the previews, they're not
    stored in the conversation: on later turns the agent looks again with view_image / view_video."""

    def __init__(self, *, vision: bool, max_side: int = 1024) -> None:
        super().__init__()
        self.vision = vision
        self.max_side = max_side

    async def _message(self, attachments: list[dict[str, Any]]) -> HumanMessage | None:
        blocks: list[dict[str, Any]] = [
            {
                "type": "text",
                "text": "[What the merchant attached to the message above, shown to you. Videos are shown as "
                "frames spread across them, in order.]",
            }
        ]
        shown = 0
        counts: dict[str, int] = {}
        for a in attachments:
            kind = a.get("kind", "image")
            counts[kind] = counts.get(kind, 0) + 1
            name = f'{kind.capitalize()} {counts[kind]} ("{a.get("filename", "")}", file id {a.get("file_id")})'
            ids = [a["file_id"]] if kind == "image" else list(a.get("frame_ids") or [])
            side = self.max_side if kind == "image" else 640
            label_done = False
            for n, file_id in enumerate(ids, 1):
                if shown >= MAX_ATTACHMENT_IMAGES:
                    break
                try:
                    jpeg = await preview_for_file(file_id, side)
                except Exception:  # noqa: BLE001 - a missing preview must not break the run
                    log.warning("attachment preview failed for %s", file_id, exc_info=True)
                    jpeg = None
                if jpeg is None:
                    continue
                if not label_done:
                    blocks.append({"type": "text", "text": name})
                    label_done = True
                if kind == "video":
                    blocks.append({"type": "text", "text": f"frame {n} of {len(ids)}"})
                blocks.append({"type": "image", "base64": base64.b64encode(jpeg).decode(), "mime_type": "image/jpeg"})
                shown += 1
        return HumanMessage(content=blocks) if shown else None  # type: ignore[arg-type]

    async def awrap_model_call(
        self, request: ModelRequest, handler: Callable[[ModelRequest], Awaitable[ModelResponse]]
    ) -> Any:
        if not self.vision:
            return await handler(request)
        index, attachments = current_attachments(request.messages)
        if not attachments:
            return await handler(request)
        message = await self._message(attachments)
        if message is None:
            return await handler(request)
        messages = [*request.messages[: index + 1], message, *request.messages[index + 1 :]]
        return await handler(request.override(messages=messages))
