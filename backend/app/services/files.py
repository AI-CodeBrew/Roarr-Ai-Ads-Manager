"""Stored files (asset versions, …): bytes in a local folder or S3, metadata in `files`."""

import asyncio
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.db.models import File

PROJECT_ROOT = Path(__file__).resolve().parents[3]


def _media_dir(s: Settings) -> Path:
    return Path(s.media_dir) if s.media_dir else PROJECT_ROOT / "var" / "media"


def _s3(s: Settings) -> Any:
    import boto3

    return boto3.client("s3", region_name=s.aws_region) if s.aws_region else boto3.client("s3")


def file_url(file_id: uuid.UUID | str) -> str:
    """Same-origin URL the UI (and markdown in replies) uses; access is checked per workspace."""
    return f"/api/files/{file_id}"


async def save_file(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    data: bytes,
    filename: str,
    content_type: str,
    kind: str = "image",
    conversation_id: uuid.UUID | None = None,
    created_by: uuid.UUID | None = None,
    asset_id: uuid.UUID | None = None,
    version: int | None = None,
    meta: dict[str, Any] | None = None,
) -> File:
    s = get_settings()
    file_id = uuid.uuid4()
    key = f"workspaces/{workspace_id}/{kind}s/{file_id}{Path(filename).suffix}"
    if s.s3_bucket:
        storage = "s3"
        await asyncio.to_thread(
            _s3(s).put_object, Bucket=s.s3_bucket, Key=s.s3_prefix + key, Body=data, ContentType=content_type
        )
    else:
        storage = "local"
        path = _media_dir(s) / key
        path.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(path.write_bytes, data)
    row = File(
        id=file_id,
        workspace_id=workspace_id,
        conversation_id=conversation_id,
        created_by=created_by,
        asset_id=asset_id,
        version=version,
        kind=kind,
        filename=filename,
        content_type=content_type,
        size_bytes=len(data),
        storage=storage,
        storage_key=key,
        meta=meta or {},
    )
    db.add(row)
    await db.commit()
    return row


async def read_file(row: File) -> bytes:
    s = get_settings()
    if row.storage == "s3":
        obj = await asyncio.to_thread(_s3(s).get_object, Bucket=s.s3_bucket, Key=s.s3_prefix + row.storage_key)
        return await asyncio.to_thread(obj["Body"].read)
    return await asyncio.to_thread((_media_dir(s) / row.storage_key).read_bytes)


async def delete_stored(row: File) -> None:
    """Remove a file's bytes from storage (best effort: a missing file is fine)."""
    s = get_settings()
    try:
        if row.storage == "s3":
            await asyncio.to_thread(_s3(s).delete_object, Bucket=s.s3_bucket, Key=s.s3_prefix + row.storage_key)
        else:
            await asyncio.to_thread((_media_dir(s) / row.storage_key).unlink, True)
    except Exception:  # noqa: BLE001 - leftover bytes are harmless; the row is what's served
        pass
