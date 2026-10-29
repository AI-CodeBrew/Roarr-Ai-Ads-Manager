"""Assets: what the agent makes for the merchant (images, videos, documents).

An asset has a title and a kind, and its content lives in `files` rows. Documents are edited in
place: an update replaces the current file (new file id, so caches stay correct; same version).
Images and videos keep versions: a revision is a new `files` row with the next version number.
Tools create assets here and announce them with the `kluck_asset` custom event, which the
stream translator turns into `asset.created` / `asset.updated` run events. The UI opens
assets in the panel next to the chat; the chat itself only shows a small card.
"""

import contextlib
import re
import uuid
from datetime import UTC, datetime
from typing import Any

from langchain_core.callbacks import adispatch_custom_event
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Asset, File
from app.services.files import delete_stored, file_url, read_file, save_file

ASSET_EVENT = "kluck_asset"
KINDS = {"image", "document", "video"}
EXTENSIONS = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "text/markdown": ".md",
    "video/mp4": ".mp4",
}


def slug(title: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return s[:60].rstrip("-") or "asset"


def filename_for(title: str, content_type: str) -> str:
    return slug(title) + EXTENSIONS.get(content_type, "")


def summary(asset: Asset, file: File) -> dict[str, Any]:
    """The latest version, as sent in run events and stored in transcript parts."""
    return {
        "id": str(asset.id),
        "kind": asset.kind,
        "title": asset.title,
        "version": file.version or asset.current_version,
        "file_id": str(file.id),
        "url": file_url(file.id),
        "content_type": file.content_type,
        "filename": file.filename,
    }


def _version(f: File) -> dict[str, Any]:
    meta = f.meta or {}
    return {
        "version": f.version,
        "file_id": str(f.id),
        "url": file_url(f.id),
        "content_type": f.content_type,
        "filename": f.filename,
        "size_bytes": f.size_bytes,
        "created_at": f.created_at.isoformat() if f.created_at else None,
        **({"prompt": meta["prompt"]} if meta.get("prompt") else {}),
        **({"note": meta["note"]} if meta.get("note") else {}),
    }


def serialize(asset: Asset, files: list[File]) -> dict[str, Any]:
    versions = sorted((f for f in files if f.version), key=lambda f: f.version or 0)
    return {
        "id": str(asset.id),
        "kind": asset.kind,
        "title": asset.title,
        "current_version": asset.current_version,
        "created_at": asset.created_at.isoformat() if asset.created_at else None,
        "updated_at": asset.updated_at.isoformat() if asset.updated_at else None,
        "versions": [_version(f) for f in versions],
    }


async def create_asset(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    conversation_id: uuid.UUID | None,
    created_by: uuid.UUID | None,
    kind: str,
    title: str,
    data: bytes,
    content_type: str,
    meta: dict[str, Any] | None = None,
) -> tuple[Asset, File]:
    if kind not in KINDS:
        raise ValueError(f"Unknown asset kind {kind}")
    title = " ".join(title.split())[:200] or "Untitled"
    asset = Asset(
        workspace_id=workspace_id,
        conversation_id=conversation_id,
        created_by=created_by,
        kind=kind,
        title=title,
        current_version=1,
    )
    db.add(asset)
    await db.flush()
    file = await save_file(
        db,
        workspace_id=workspace_id,
        conversation_id=conversation_id,
        created_by=created_by,
        asset_id=asset.id,
        version=1,
        kind=kind,
        data=data,
        filename=filename_for(title, content_type),
        content_type=content_type,
        meta=meta,
    )
    await db.refresh(asset)
    return asset, file


async def add_version(
    db: AsyncSession,
    asset: Asset,
    *,
    data: bytes,
    content_type: str,
    created_by: uuid.UUID | None,
    title: str | None = None,
    meta: dict[str, Any] | None = None,
) -> File:
    if title:
        asset.title = " ".join(title.split())[:200]
    asset.current_version += 1
    asset.updated_at = datetime.now(UTC)
    file = await save_file(
        db,
        workspace_id=asset.workspace_id,
        conversation_id=asset.conversation_id,
        created_by=created_by,
        asset_id=asset.id,
        version=asset.current_version,
        kind=asset.kind,
        data=data,
        filename=filename_for(asset.title, content_type),
        content_type=content_type,
        meta=meta,
    )
    await db.refresh(asset)
    return file


async def replace_current(
    db: AsyncSession,
    asset: Asset,
    *,
    data: bytes,
    content_type: str,
    created_by: uuid.UUID | None,
    title: str | None = None,
    meta: dict[str, Any] | None = None,
) -> File:
    """Edit in place: swap the current version's file for new content. No new version is created."""
    old = await current_file(db, asset)
    if title:
        asset.title = " ".join(title.split())[:200]
    asset.updated_at = datetime.now(UTC)
    await db.delete(old)
    await db.flush()
    file = await save_file(
        db,
        workspace_id=asset.workspace_id,
        conversation_id=asset.conversation_id,
        created_by=created_by,
        asset_id=asset.id,
        version=asset.current_version,
        kind=asset.kind,
        data=data,
        filename=filename_for(asset.title, content_type),
        content_type=content_type,
        meta=meta,
    )
    await db.refresh(asset)
    await delete_stored(old)
    return file


async def get_asset(db: AsyncSession, asset_id: str, workspace_id: uuid.UUID) -> Asset | None:
    try:
        aid = uuid.UUID(str(asset_id).strip())
    except ValueError:
        return None
    asset = await db.get(Asset, aid)
    return asset if asset is not None and asset.workspace_id == workspace_id else None


async def current_file(db: AsyncSession, asset: Asset) -> File:
    file = await db.scalar(select(File).where(File.asset_id == asset.id, File.version == asset.current_version))
    if file is None:
        raise LookupError(f"Asset {asset.id} has no version {asset.current_version}")
    return file


async def read_current(db: AsyncSession, asset: Asset) -> tuple[File, bytes]:
    file = await current_file(db, asset)
    return file, await read_file(file)


async def conversation_assets(db: AsyncSession, conversation_id: uuid.UUID) -> list[dict[str, Any]]:
    assets = list(
        await db.scalars(select(Asset).where(Asset.conversation_id == conversation_id).order_by(Asset.created_at))
    )
    if not assets:
        return []
    files = await db.scalars(select(File).where(File.asset_id.in_([a.id for a in assets])))
    by_asset: dict[uuid.UUID, list[File]] = {}
    for f in files:
        by_asset.setdefault(f.asset_id, []).append(f)  # type: ignore[arg-type]
    return [serialize(a, by_asset.get(a.id, [])) for a in assets]


async def announce(asset: Asset, file: File, *, created: bool) -> None:
    """Tell the run stream (and so the UI) about a new asset or version. No-op outside a run."""
    with contextlib.suppress(RuntimeError):
        await adispatch_custom_event(ASSET_EVENT, {"created": created, "asset": summary(asset, file)})
