"""Image helpers for the image tools: resolving references, previews the agent can look at,
output sizes for the image model, and flattening transparent logos. Pillow only.
"""

import asyncio
import io
import re
import uuid
from collections import OrderedDict
from dataclasses import dataclass
from typing import Literal

import httpx
from PIL import Image, ImageOps, ImageStat

from app.db.models import File
from app.db.session import SessionLocal
from app.services import assets as asset_svc
from app.services.files import read_file, save_file

MAX_IMAGE_BYTES = 20 * 1024 * 1024
_ID = re.compile(r"(?:/api/files/)?([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})", re.I)

Aspect = Literal["1:1", "4:5", "9:16", "16:9", "2:3", "3:2", "1.91:1"]
# Output sizes for GPT Image 2.5 (multiples of 16, within its pixel limits).
ASPECT_SIZES: dict[str, str] = {
    "1:1": "1024x1024",
    "4:5": "1024x1280",
    "9:16": "1008x1792",
    "16:9": "1792x1008",
    "2:3": "1024x1536",
    "3:2": "1536x1024",
    "1.91:1": "1536x800",
}
# Older GPT Image models only take these.
LEGACY_SIZES = {"1:1": "1024x1024", "4:5": "1024x1536", "9:16": "1024x1536", "2:3": "1024x1536",
                "16:9": "1536x1024", "3:2": "1536x1024", "1.91:1": "1536x1024"}  # fmt: skip


def size_for(aspect: str, model: str, custom: str | None = None) -> str:
    """The API `size` for an aspect ratio (or a custom WxH) on this model."""
    if custom:
        problem = check_custom_size(custom, model)
        if problem:
            raise ValueError(problem)
        return custom
    if aspect == "auto":
        return "auto"
    table = ASPECT_SIZES if model.startswith("gpt-image-2.5") else LEGACY_SIZES
    if aspect not in table:
        raise ValueError(f"Unknown aspect {aspect}; use one of {', '.join(ASPECT_SIZES)} or auto")
    return table[aspect]


def check_custom_size(size: str, model: str) -> str | None:
    m = re.fullmatch(r"(\d{3,4})x(\d{3,4})", size.strip())
    if not m:
        return "Custom size must look like 1080x1350"
    if not model.startswith("gpt-image-2.5"):
        return f"{model} only supports 1024x1024, 1536x1024 and 1024x1536; use an aspect instead"
    w, h = int(m.group(1)), int(m.group(2))
    if w % 16 or h % 16:
        return "Width and height must be multiples of 16 (e.g. 1088x1360)"
    if max(w, h) > 3840:
        return "The longest side can be at most 3840 px"
    if max(w, h) / min(w, h) > 3:
        return "The aspect ratio can be at most 3:1"
    if not 655_360 <= w * h <= 8_294_400:
        return "Total pixels must be between 655,360 and 8,294,400"
    return None


# -- references -------------------------------------------------------------


@dataclass
class LoadedImage:
    data: bytes
    content_type: str
    filename: str
    file_id: uuid.UUID | None = None
    label: str = ""


async def load_image(ref: str, workspace_id: uuid.UUID, *, keep_url_copy: bool = False) -> LoadedImage:
    """An image asset id (its current version), a stored file id, or an http(s) image URL.

    With `keep_url_copy`, a downloaded image is stored as a `reference` file so it can be
    previewed and reused by id."""
    ref = ref.strip()
    match = _ID.fullmatch(ref)
    if match:
        async with SessionLocal() as db:
            asset = await asset_svc.get_asset(db, match.group(1), workspace_id)
            if asset is not None:
                if asset.kind != "image":
                    raise ValueError(f'"{asset.title}" is a {asset.kind}, not an image')
                row, data = await asset_svc.read_current(db, asset)
                return LoadedImage(data, row.content_type, row.filename, row.id, asset.title)
            row = await db.get(File, uuid.UUID(match.group(1)))
            if row is None or row.workspace_id != workspace_id or not row.content_type.startswith("image/"):
                raise ValueError(f"Unknown image {ref}")
            return LoadedImage(await read_file(row), row.content_type, row.filename, row.id, row.filename)
    if not ref.startswith(("http://", "https://")):
        raise ValueError(f"Expected an asset id, file id or image URL, got '{ref[:80]}'")
    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
        r = await client.get(ref)
    r.raise_for_status()
    content_type = r.headers.get("content-type", "").split(";")[0].strip()
    if not content_type.startswith("image/"):
        raise ValueError(f"{ref[:80]} is not an image ({content_type or 'unknown type'})")
    if len(r.content) > MAX_IMAGE_BYTES:
        raise ValueError(f"{ref[:80]} is larger than 20 MB")
    ext = content_type.split("/")[-1].replace("jpeg", "jpg").split("+")[0]
    image = LoadedImage(r.content, content_type, f"reference.{ext}", None, ref)
    if keep_url_copy:
        async with SessionLocal() as db:
            row = await save_file(
                db,
                workspace_id=workspace_id,
                data=r.content,
                filename=image.filename,
                content_type=content_type,
                kind="reference",
                meta={"source_url": ref},
            )
        image.file_id = row.id
    return image


# -- previews for the model ---------------------------------------------------

_previews: "OrderedDict[str, bytes]" = OrderedDict()


def preview_jpeg(data: bytes, max_side: int = 768) -> bytes:
    """A small JPEG of an image for the model to look at. Transparency shows on light grey."""
    with Image.open(io.BytesIO(data)) as im:
        im = ImageOps.exif_transpose(im)
        im.thumbnail((max_side, max_side))
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            bg = Image.new("RGBA", im.size, (236, 236, 236, 255))
            bg.alpha_composite(im)
            im = bg
        out = io.BytesIO()
        im.convert("RGB").save(out, "JPEG", quality=80)
        return out.getvalue()


async def preview_for_file(file_id: str, max_side: int = 768) -> bytes | None:
    """Cached preview of a stored file (files never change, so the cache never goes stale)."""
    key = f"{file_id}:{max_side}"
    if key in _previews:
        _previews.move_to_end(key)
        return _previews[key]
    async with SessionLocal() as db:
        row = await db.get(File, uuid.UUID(file_id))
        if row is None or not row.content_type.startswith("image/"):
            return None
        data = await read_file(row)
    preview = await asyncio.to_thread(preview_jpeg, data, max_side)
    _previews[key] = preview
    if len(_previews) > 200:
        _previews.popitem(last=False)
    return preview


def flatten_transparency(data: bytes) -> bytes | None:
    """A logo with a transparent background, flattened onto a contrasting solid one.

    Image models drop the alpha channel, and the transparent pixels of most PNGs are black, so a
    dark logo arrives as dark-on-black and the model can't see it. A dark mark goes on white, a
    light one on near-black. Returns None when there is (almost) no transparency."""
    with Image.open(io.BytesIO(data)) as im:
        if im.mode not in ("RGBA", "LA", "P"):
            return None
        rgba = im.convert("RGBA")
    alpha = rgba.getchannel("A")
    total = rgba.width * rgba.height
    visible = alpha.point(lambda a: 255 if a > 32 else 0)
    shown = visible.histogram()[255]
    if not total or not shown or (total - shown) / total < 0.02:
        return None
    luma = ImageStat.Stat(rgba.convert("L"), mask=visible).mean[0]
    flat = Image.new("RGB", rgba.size, (255, 255, 255) if luma < 128 else (17, 17, 17))
    flat.paste(rgba, mask=alpha)
    out = io.BytesIO()
    flat.save(out, "PNG")
    return out.getvalue()


def image_info(data: bytes) -> tuple[int, int, bool]:
    with Image.open(io.BytesIO(data)) as im:
        return im.width, im.height, im.mode in ("RGBA", "LA") or "transparency" in im.info
