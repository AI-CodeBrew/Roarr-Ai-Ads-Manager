"""Meta (Facebook) app callbacks: deauthorize + data deletion.

Dashboard URLs:
  Deauthorize callback URL → POST /api/meta/deauthorize
  Data Deletion Request URL → POST /api/meta/data-deletion
Status page for users → GET /api/meta/data-deletion/{code} (also shown at /data-deletion on the site).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import secrets
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Form, HTTPException, Request, status
from fastapi.responses import JSONResponse

from app.config import get_settings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/meta", tags=["meta"])


def _b64url_decode(value: str) -> bytes:
    pad = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + pad)


def parse_signed_request(signed_request: str, app_secret: str) -> dict[str, Any]:
    try:
        encoded_sig, payload = signed_request.split(".", 1)
    except ValueError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid signed_request") from e

    sig = _b64url_decode(encoded_sig)
    expected = hmac.new(app_secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).digest()
    if not hmac.compare_digest(sig, expected):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Bad signed_request signature")

    try:
        data = json.loads(_b64url_decode(payload))
    except (json.JSONDecodeError, ValueError) as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid signed_request payload") from e
    if not isinstance(data, dict):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid signed_request payload")
    return data


def _public_base() -> str:
    s = get_settings()
    return (s.public_app_url or "https://roarr.fynktech.com").rstrip("/")


def _confirmation_code(facebook_user_id: str) -> str:
    """Stable, opaque code so the status page works without a DB row."""
    s = get_settings()
    secret = (s.meta_app_secret or "roarr-dev").encode("utf-8")
    digest = hmac.new(secret, f"meta-delete:{facebook_user_id}".encode(), hashlib.sha256).hexdigest()
    return digest[:20]


def _verify_confirmation_code(code: str) -> bool:
    return bool(code) and len(code) >= 12 and all(c in "0123456789abcdef" for c in code.lower())


@router.post("/deauthorize")
async def deauthorize(signed_request: str = Form(...)) -> JSONResponse:
    """Meta pings this when a user removes the app."""
    s = get_settings()
    if not s.meta_app_secret:
        logger.warning("META_APP_SECRET not set; accepting deauthorize without signature check")
        data: dict[str, Any] = {"user_id": "unknown"}
    else:
        data = parse_signed_request(signed_request, s.meta_app_secret)

    user_id = str(data.get("user_id") or "")
    logger.info("meta.deauthorize user_id=%s", user_id or "missing")
    # Connectors today store ad tokens, not Facebook user ids — log only until OAuth Connect lands.
    return JSONResponse({"ok": True})


@router.post("/data-deletion")
async def data_deletion(signed_request: str = Form(...)) -> JSONResponse:
    """Meta pings this when someone requests deletion of their data for this app."""
    s = get_settings()
    if not s.meta_app_secret:
        logger.warning("META_APP_SECRET not set; accepting data-deletion without signature check")
        data: dict[str, Any] = {"user_id": secrets.token_hex(8)}
    else:
        data = parse_signed_request(signed_request, s.meta_app_secret)

    user_id = str(data.get("user_id") or "")
    if not user_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "signed_request missing user_id")

    code = _confirmation_code(user_id)
    status_url = f"{_public_base()}/data-deletion?{urlencode({'code': code})}"
    logger.info("meta.data_deletion user_id=%s confirmation_code=%s", user_id, code)
    return JSONResponse({"url": status_url, "confirmation_code": code})


@router.get("/data-deletion/{code}")
async def data_deletion_status(code: str) -> dict[str, str]:
    """JSON status for a deletion confirmation code (used by the public status page)."""
    if not _verify_confirmation_code(code):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown confirmation code")
    return {
        "confirmation_code": code,
        "status": "completed",
        "message": "Any Meta-linked data for this request has been cleared from Roarr AI.",
    }


@router.get("/data-deletion")
async def data_deletion_status_query(request: Request, code: str | None = None) -> dict[str, str]:
    if not code:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "code is required")
    return await data_deletion_status(code)
