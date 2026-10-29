"""Files the merchant attaches to a message: images and videos.

An upload is a `files` row of kind "upload" in the workspace. It's checked when it arrives (a real
image or video, a type the models accept, within the size limits) and described in its `meta` so the
UI and the agent don't need to open it again: width and height, and for a video its length plus a few
frames saved as their own files (kind "frame"). The first frame is the video's poster in the chat;
the frames are what the agent is shown of the video.

Messages carry attachments as `attachment` parts (see `attachment_part`); the agent gets the file
ids in the message text and, on vision models, sees them (`app/agent/vision.py`).
"""

import asyncio
import io
import uuid
from typing import Any

from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import File
from app.services import media
from app.services.files import file_url, save_file

IMAGE_TYPES = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "image/gif": "gif"}
VIDEO_TYPES = {"video/mp4": "mp4", "video/quicktime": "mov", "video/webm": "webm"}
MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_VIDEO_BYTES = 200 * 1024 * 1024
MAX_VIDEO_SECONDS = 5 * 60
VIDEO_FRAMES = 4
MAX_ATTACHMENTS = 10


class UploadError(ValueError):
    """Something the merchant can fix (wrong type, too big, not readable): the message says how."""


def kind_of(content_type: str) -> str | None:
    if content_type in IMAGE_TYPES:
        return "image"
    if content_type in VIDEO_TYPES:
        return "video"
    return None


def _image_meta(data: bytes) -> dict[str, Any]:
    try:
        with Image.open(io.BytesIO(data)) as im:
            im.verify()
        with Image.open(io.BytesIO(data)) as im:
            w, h = ImageOps.exif_transpose(im).size
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise UploadError("That image couldn't be read. Try saving it as a JPG or PNG.") from exc
    return {"width": w, "height": h}


def _frame_size(jpeg: bytes) -> tuple[int, int]:
    with Image.open(io.BytesIO(jpeg)) as im:
        return im.size


def _clean_name(filename: str, ext: str) -> str:
    name = "".join(c for c in (filename or "").strip() if c.isprintable() and c not in '\\/:*?"<>|').strip(". ")
    name = name[:120] or "upload"
    return name if "." in name else f"{name}.{ext}"


async def save_upload(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    data: bytes,
    filename: str,
    content_type: str,
) -> File:
    content_type = (content_type or "").split(";")[0].strip().lower()
    kind = kind_of(content_type)
    if kind is None:
        if content_type in ("image/heic", "image/heif"):
            raise UploadError("HEIC photos aren't supported yet. Export it as a JPG and attach that.")
        raise UploadError("Attach an image (JPG, PNG, WebP, GIF) or a video (MP4, MOV, WebM).")
    if not data:
        raise UploadError("The file is empty.")
    limit = MAX_IMAGE_BYTES if kind == "image" else MAX_VIDEO_BYTES
    if len(data) > limit:
        raise UploadError(f"{'Images' if kind == 'image' else 'Videos'} can be up to {limit // (1024 * 1024)} MB.")
    ext = (IMAGE_TYPES | VIDEO_TYPES)[content_type]
    name = _clean_name(filename, ext)

    meta: dict[str, Any] = {"media": kind}
    frames: list[bytes] = []
    if kind == "image":
        meta |= await asyncio.to_thread(_image_meta, data)
    else:
        try:
            seconds = await media.duration(data)
            frames = await media.frames(data, VIDEO_FRAMES, width=768)
        except media.MediaError as exc:
            raise UploadError("That video couldn't be read. Try exporting it as an MP4.") from exc
        if seconds > MAX_VIDEO_SECONDS:
            raise UploadError(f"Videos can be up to {MAX_VIDEO_SECONDS // 60} minutes long.")
        meta["duration"] = round(seconds, 2)
        if frames:
            w, h = await asyncio.to_thread(_frame_size, frames[0])
            meta |= {"frame_width": w, "frame_height": h}

    row = await save_file(
        db,
        workspace_id=workspace_id,
        created_by=user_id,
        data=data,
        filename=name,
        content_type=content_type,
        kind="upload",
        meta=meta,
    )
    if frames:
        ids = []
        length = meta["duration"]
        for i, jpeg in enumerate(frames, 1):
            frame = await save_file(
                db,
                workspace_id=workspace_id,
                created_by=user_id,
                data=jpeg,
                filename=f"{name.rsplit('.', 1)[0]}-frame-{i}.jpg",
                content_type="image/jpeg",
                kind="frame",
                meta={"video_file_id": str(row.id), "at_seconds": round(length * i / (len(frames) + 1), 2)},
            )
            ids.append(str(frame.id))
        row.meta = {**meta, "frame_ids": ids}
        await db.commit()
    return row


def attachment_part(row: File) -> dict[str, Any]:
    """How an upload is carried on a message (and shown in the chat)."""
    meta = row.meta or {}
    part: dict[str, Any] = {
        "type": "attachment",
        "file_id": str(row.id),
        "kind": meta.get("media") or kind_of(row.content_type) or "image",
        "filename": row.filename,
        "content_type": row.content_type,
        "size_bytes": row.size_bytes,
        "url": file_url(row.id),
    }
    for key in ("width", "height", "duration"):
        if meta.get(key) is not None:
            part[key] = meta[key]
    if meta.get("frame_ids"):
        part["frame_ids"] = meta["frame_ids"]
        part["poster_url"] = file_url(meta["frame_ids"][0])
    return part


def _fmt_seconds(s: float) -> str:
    return f"{s:.0f} s" if s >= 10 else f"{s:.1f} s"


def describe_for_agent(parts: list[dict[str, Any]]) -> str:
    """The note added to the merchant's message so the agent knows what's attached and by which id."""
    if not parts:
        return ""
    lines = []
    counts = {"image": 0, "video": 0}
    for p in parts:
        kind = p.get("kind", "image")
        counts[kind] = counts.get(kind, 0) + 1
        size = f"{p['width']}x{p['height']}" if p.get("width") else ""
        bits = [b for b in (size, _fmt_seconds(p["duration"]) if p.get("duration") else "") if b]
        detail = f", {', '.join(bits)}" if bits else ""
        lines.append(f'- {kind.capitalize()} {counts[kind]}: "{p["filename"]}"{detail} (file id {p["file_id"]})')
    return (
        f"[The merchant attached {len(parts)} file{'s' if len(parts) != 1 else ''} to this message:\n"
        + "\n".join(lines)
        + "\nUse the file ids: view_image / view_video to look at them, or pass them on (as a product photo, a "
        "style or layout reference, an image to edit, a video to take after) to a director in its brief.]"
    )
