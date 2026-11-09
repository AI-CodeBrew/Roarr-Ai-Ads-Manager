"""Put Kluck's images and videos into the merchant's Meta ad account, so ads can use them.

Ad creatives can't point at Kluck's files (they're private), so the file itself is uploaded to the ad
account's media library: an image gives back an image hash, a video a video id (plus a thumbnail hash,
which video creatives need). Uploading publishes nothing and spends nothing, so it needs no approval;
creating the creative and the ad (meta_write) does.
"""

import asyncio
import io
import json
import uuid
from typing import Any

from langchain.tools import ToolRuntime
from langchain_core.tools import tool
from PIL import Image
from sqlalchemy.orm.attributes import flag_modified

from app.agent.context import RunContext
from app.db.models import File
from app.db.session import SessionLocal
from app.integrations.errors import PlatformError
from app.services import assets as asset_svc
from app.services import media, platform_data
from app.services.files import read_file
from app.tools.registry import requires_connector

META_IMAGE_TYPES = {"image/jpeg", "image/png"}
VIDEO_CHECKS = 12  # wait up to ~a minute for Meta to finish processing a video
VIDEO_POLL = 5  # seconds between checks


def _meta_image(data: bytes, content_type: str) -> tuple[bytes, str]:
    """Meta's image library takes JPEG and PNG."""
    if content_type in META_IMAGE_TYPES:
        return data, "png" if content_type == "image/png" else "jpg"
    img = Image.open(io.BytesIO(data))
    out = io.BytesIO()
    if img.mode in ("RGBA", "LA", "P"):
        img.convert("RGBA").save(out, format="PNG")
        return out.getvalue(), "png"
    img.convert("RGB").save(out, format="JPEG", quality=95)
    return out.getvalue(), "jpg"


async def _resolve(ref: str, workspace_id: uuid.UUID) -> tuple[File, str, str] | str:
    """(file row, kind image|video, title) for an asset id (current version) or an attached file id."""
    ref = ref.strip()
    try:
        ref_id = uuid.UUID(ref)
    except ValueError:
        return f"{ref[:80]} isn't an asset id or file id."
    async with SessionLocal() as db:
        asset = await asset_svc.get_asset(db, ref, workspace_id)
        if asset is not None:
            if asset.kind not in ("image", "video"):
                return f'"{asset.title}" is a {asset.kind}; only images and videos can go into an ad.'
            row = await asset_svc.current_file(db, asset)
            return row, asset.kind, asset.title
        row = await db.get(File, ref_id)
    if row is None or row.workspace_id != workspace_id:
        return f"No image or video with id {ref} in this workspace."
    if row.content_type.startswith("image/"):
        return row, "image", row.filename
    if row.content_type.startswith("video/"):
        return row, "video", row.filename
    return f"{row.filename} is {row.content_type}; only images and videos can go into an ad."


async def _remember(file_id: uuid.UUID, account: str, saved: dict[str, Any]) -> None:
    async with SessionLocal() as db:
        row = await db.get(File, file_id)
        if row is None:
            return
        meta = dict(row.meta or {})
        uploads = dict(meta.get("meta_uploads") or {})
        uploads[account] = saved
        meta["meta_uploads"] = uploads
        row.meta = meta
        flag_modified(row, "meta")
        await db.commit()


async def _video_status(workspace_id: uuid.UUID, video_id: str) -> str:
    """Wait (briefly) until Meta has processed the video: ads can't use it before then."""
    status = "processing"
    for _ in range(VIDEO_CHECKS):
        async with SessionLocal() as db:
            body = await platform_data.meta_call(
                db, workspace_id, method="GET", path=video_id, params={"fields": "status"}, allow_write=False
            )
        status = ((body.get("status") or {}).get("video_status") or "processing").lower()
        if status in ("ready", "error"):
            return status
        await asyncio.sleep(VIDEO_POLL)
    return status


@requires_connector("meta")
@tool
async def meta_upload_creative(asset: str, runtime: ToolRuntime[RunContext]) -> str:
    """Put an image or video from Kluck into the connected Meta ad account's media library, so an ad
    creative can use it. `asset`: an image or video asset id from the asset panel (its current version is
    uploaded) or the file id of an image/video the merchant attached.

    Returns the ids for `POST act_…/adcreatives` (see the meta-ad-creation skill):
    - image: `image_hash` → object_story_spec.link_data.image_hash
    - video: `video_id` → object_story_spec.video_data.video_id, and `thumbnail_image_hash` →
      video_data.image_hash (video creatives need a thumbnail)

    Uploading publishes nothing and spends nothing, so it needs no approval. The same version is
    uploaded once per ad account; asking again returns the saved ids."""
    workspace_id = uuid.UUID(runtime.context.workspace_id)
    found = await _resolve(asset, workspace_id)
    if isinstance(found, str):
        return json.dumps({"ok": False, "error": {"code": "not_found", "message": found}})
    row, kind, title = found
    try:
        async with SessionLocal() as db:
            creds_account = (await platform_data._creds(db, workspace_id, "meta"))["ad_account_id"]
        saved = ((row.meta or {}).get("meta_uploads") or {}).get(creds_account)
        if saved and (kind == "image" or saved.get("status") == "ready"):
            return json.dumps({"ok": True, "already_uploaded": True, "kind": kind, "title": title, **saved})

        data = await read_file(row)
        if kind == "image":
            body, ext = _meta_image(data, row.content_type)
            async with SessionLocal() as db:
                up = await platform_data.meta_upload(
                    db, workspace_id, kind="image", filename=f"kluck-{row.id}.{ext}", data=body, title=title
                )
            result = {"ad_account_id": up["ad_account_id"], "image_hash": up["hash"], "image_url": up.get("url")}
        else:
            if saved and saved.get("video_id"):  # uploaded before, still processing then
                video_id, thumb = saved["video_id"], saved.get("thumbnail_image_hash")
            else:
                async with SessionLocal() as db:
                    up = await platform_data.meta_upload(
                        db, workspace_id, kind="video", filename=f"kluck-{row.id}.mp4", data=data, title=title
                    )
                video_id, thumb = up["video_id"], None
                try:
                    still = (await media.frames(data, 1, width=1080))[0]
                    async with SessionLocal() as db:
                        t = await platform_data.meta_upload(
                            db,
                            workspace_id,
                            kind="image",
                            filename=f"kluck-{row.id}-thumb.jpg",
                            data=still,
                            title=title,
                        )
                    thumb = t["hash"]
                except (media.MediaError, IndexError):
                    thumb = None
            status = await _video_status(workspace_id, video_id)
            result = {
                "ad_account_id": creds_account,
                "video_id": video_id,
                "thumbnail_image_hash": thumb,
                "status": status,
            }
        await _remember(row.id, creds_account, result)
    except PlatformError as exc:
        return json.dumps({"ok": False, "error": exc.as_dict()})

    note = ""
    if kind == "video" and result["status"] != "ready":
        note = (
            "Meta is still processing the video; a creative may fail until it's ready. Call this tool again in "
            "a minute to check (it won't upload twice)."
            if result["status"] != "error"
            else "Meta couldn't process this video. Try another render or format."
        )
    return json.dumps({"ok": True, "kind": kind, "title": title, **result, **({"note": note} if note else {})})
