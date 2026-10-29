import re
import uuid
from typing import Any
from urllib.parse import unquote

from fastapi import APIRouter, HTTPException, Request, Response, status

from app.api.deps import DB, CurrentUser, CurrentWorkspace, require_workspace_member
from app.db.models import File
from app.services import uploads
from app.services.files import read_file

router = APIRouter(tags=["files"])
_RANGE = re.compile(r"bytes=(\d*)-(\d*)$")


def _byte_range(header: str | None, size: int) -> tuple[int, int] | None:
    """(start, end) inclusive for a single `Range: bytes=...` request; None to send the whole file.
    Browsers need ranges to play and seek videos (Safari won't play a video without them)."""
    m = _RANGE.match((header or "").strip())
    if not m or not size:
        return None
    first, last = m.groups()
    if first == "" and last == "":
        return None
    if first == "":  # the last N bytes
        start, end = max(size - int(last), 0), size - 1
    else:
        start, end = int(first), min(int(last), size - 1) if last else size - 1
    if start >= size or start > end:
        raise HTTPException(
            status.HTTP_416_RANGE_NOT_SATISFIABLE, "Range not satisfiable", headers={"Content-Range": f"bytes */{size}"}
        )
    return start, end


@router.get("/files/{file_id}")
async def get_file(file_id: uuid.UUID, request: Request, user: CurrentUser, db: DB, download: bool = False) -> Response:
    row = await db.get(File, file_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found")
    await require_workspace_member(db, row.workspace_id, user)
    try:
        data = await read_file(row)
    except (FileNotFoundError, OSError):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File is missing from storage") from None
    disposition = "attachment" if download else "inline"
    headers = {
        "Content-Disposition": f'{disposition}; filename="{row.filename}"',
        "Cache-Control": "private, max-age=31536000, immutable",
        "Accept-Ranges": "bytes",
    }
    span = _byte_range(request.headers.get("range"), len(data))
    if span is None:
        return Response(data, media_type=row.content_type, headers=headers)
    start, end = span
    headers["Content-Range"] = f"bytes {start}-{end}/{len(data)}"
    return Response(data[start : end + 1], status_code=206, media_type=row.content_type, headers=headers)


@router.post("/workspaces/{workspace_id}/uploads", status_code=status.HTTP_201_CREATED)
async def upload(
    request: Request, ws: CurrentWorkspace, user: CurrentUser, db: DB, filename: str = ""
) -> dict[str, Any]:
    """Attach a file to a message: the raw bytes as the body, its type as Content-Type, its name in
    `?filename=`. Returns the attachment (file id, kind, size, length, poster) to send with the message."""
    declared = int(request.headers.get("content-length") or 0)
    if declared > uploads.MAX_VIDEO_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Files can be up to 200 MB.")
    data = await request.body()
    try:
        row = await uploads.save_upload(
            db,
            workspace_id=ws.id,
            user_id=user.id,
            data=data,
            filename=unquote(filename),
            content_type=request.headers.get("content-type", ""),
        )
    except uploads.UploadError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    return uploads.attachment_part(row)
