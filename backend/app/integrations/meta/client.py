"""Meta Graph / Marketing API."""

import json
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

from app.integrations.errors import PlatformError

GRAPH_URL = "https://graph.facebook.com"
WRITE_METHODS = {"POST", "DELETE"}
# Endpoints that deal with tokens/permissions, not ads data.
_BLOCKED_PREFIXES = ("oauth", "debug_token", "me/permissions", "access_token")


def normalize_path(path: str) -> str:
    p = path.strip()
    if "://" in p or p.startswith("//"):
        raise PlatformError("invalid_path", "Pass a Graph API path like 'act_123/insights', not a full URL")
    p = p.lstrip("/")
    if p.startswith("v") and "/" in p and p.split("/", 1)[0][1:].replace(".", "").isdigit():
        p = p.split("/", 1)[1]  # drop a version prefix such as v24.0/
    if not p or ".." in p.split("/") or "?" in p or "#" in p:
        raise PlatformError("invalid_path", f"Invalid Graph API path '{path}'. Put query values in params.")
    if p.lower().startswith(_BLOCKED_PREFIXES):
        raise PlatformError("blocked_path", f"'{p}' isn't available through Kluck")
    return p


def _encode(value: Any) -> str:
    """Graph API params are strings; structured values (lists, filters, time_range) are JSON."""
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return str(value)
    return json.dumps(value)


def _strip_token_from_url(url: str) -> str:
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query) if k not in ("access_token", "appsecret_proof")]
    return urlunsplit(parts._replace(query=urlencode(query)))


def redact(value: Any, secret: str) -> Any:
    """Remove the token from a response: paging URLs and any echoed string."""
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if k in ("next", "previous") and isinstance(v, str) and v.startswith("http"):
                out[k] = _strip_token_from_url(v).replace(secret, "[redacted]")
            else:
                out[k] = redact(v, secret)
        return out
    if isinstance(value, list):
        return [redact(v, secret) for v in value]
    if isinstance(value, str) and secret and secret in value:
        return value.replace(secret, "[redacted]")
    return value


# Meta error codes (https://developers.facebook.com/docs/marketing-api/error-reference).
AUTH_CODES = {190, 102}
RATE_CODES = {4, 17, 32, 613, 80000, 80003, 80004}
PERMISSION_CODES = {10, 3, 294, *range(200, 300)}
PENDING_ACTION_CODES = {31}


def _blame_fields(error_data: Any) -> list[str]:
    """Meta's error_data is often a JSON string with blame_field_specs: the fields it objects to."""
    data = error_data
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except ValueError:
            return []
    if not isinstance(data, dict):
        return []
    fields: list[str] = []
    for spec in data.get("blame_field_specs") or []:
        if isinstance(spec, list):
            fields.append(".".join(str(x) for x in spec))
        elif isinstance(spec, str):
            fields.append(spec)
    return fields


def error_from(err: dict[str, Any], status: int, access_token: str = "") -> PlatformError:
    """A PlatformError that keeps everything Meta said: its generic message ("Invalid parameter") is
    useless on its own; the subcode, the user-facing title/message and the blamed fields say what to fix."""
    code = err.get("code")
    sub = err.get("error_subcode")
    message = redact(err.get("message") or f"Meta returned {status}", access_token)
    title = redact(err.get("error_user_title") or "", access_token)
    user_msg = redact(err.get("error_user_msg") or "", access_token)
    blame = _blame_fields(err.get("error_data"))
    details = {
        k: v
        for k, v in {
            "meta_code": code,
            "meta_subcode": sub,
            "type": err.get("type"),
            "user_title": title,
            "user_message": user_msg,
            "fields": blame,
            "fbtrace_id": err.get("fbtrace_id"),
        }.items()
        if v not in (None, "", [])
    }
    label = f"Meta error {code or status}" + (f" (subcode {sub})" if sub else "")
    text = f"{label}: {message}"
    if title or user_msg:
        text += f" | {title}{': ' if title and user_msg else ''}{user_msg}"
    if blame:
        text += f" | field: {', '.join(blame)}"

    if code in AUTH_CODES or status == 401:
        return PlatformError(
            "auth_failed",
            "Meta rejected the access token (expired, revoked or the password changed). The merchant needs to "
            f"paste a new token on the Connectors page. ({text})",
            401,
            details=details,
        )
    if code in RATE_CODES:
        return PlatformError("rate_limited", f"Meta rate limit: {text}", 429, retryable=True, details=details)
    if code in PENDING_ACTION_CODES:
        return PlatformError(
            "needs_merchant_action",
            "Meta is waiting for the merchant to do something in Ads Manager or Business Settings first (accept "
            "terms or a policy, confirm the payment method, or finish a security check). Nothing will work "
            f"until they do; retrying won't help. ({text})",
            403,
            details=details,
        )
    if code in PERMISSION_CODES:
        return PlatformError(
            "permission_denied",
            "The connected Meta token isn't allowed to do this. The merchant may need a token with more "
            "permissions (ads_management, pages_manage_ads, pages_read_engagement, business_management) or the "
            f"Advertise role on the Page/ad account. ({text})",
            403,
            details=details,
        )
    return PlatformError("upstream_error", text, 400, details=details)


async def request(
    *,
    access_token: str,
    api_version: str,
    method: str,
    path: str,
    params: dict[str, Any] | None = None,
    internal: bool = False,
) -> dict[str, Any]:
    """`internal`: Kluck's own checks may read token metadata (me/permissions), which the agent can't."""
    method = method.upper()
    if method not in {"GET", *WRITE_METHODS}:
        raise PlatformError("invalid_method", "Method must be GET, POST or DELETE")
    clean = {k: v for k, v in (params or {}).items() if k not in ("access_token", "appsecret_proof")}
    flat = {k: _encode(v) for k, v in clean.items()}
    url = f"{GRAPH_URL}/{api_version}/{path.strip().lstrip('/') if internal else normalize_path(path)}"
    async with httpx.AsyncClient(timeout=60.0) as client:
        try:
            if method == "GET":
                r = await client.get(url, params={**flat, "access_token": access_token})
            else:
                r = await client.request(method, url, data={**flat, "access_token": access_token})
        except httpx.HTTPError as exc:
            raise PlatformError("network_error", f"Couldn't reach Meta: {exc}", 502, retryable=True) from None
    try:
        body = r.json()
    except ValueError:
        body = {"raw": r.text[:2000]}
    if r.status_code >= 400 or (isinstance(body, dict) and "error" in body):
        err = body.get("error", {}) if isinstance(body, dict) else {}
        raise error_from(err if isinstance(err, dict) else {}, r.status_code, access_token)
    return redact(body, access_token)


async def _post_upload(
    url: str, *, access_token: str, data: dict[str, str], files: dict[str, Any] | None, seconds: float
) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=seconds) as client:
        try:
            r = await client.post(url, data={**data, "access_token": access_token}, files=files)
        except httpx.HTTPError as exc:
            raise PlatformError("network_error", f"Couldn't reach Meta: {exc}", 502, retryable=True) from None
    try:
        body = r.json()
    except ValueError:
        body = {"raw": r.text[:2000]}
    if r.status_code >= 400 or (isinstance(body, dict) and "error" in body):
        err = body.get("error", {}) if isinstance(body, dict) else {}
        raise error_from(err if isinstance(err, dict) else {}, r.status_code, access_token)
    return redact(body, access_token)


async def upload_image(
    *, access_token: str, api_version: str, ad_account_id: str, filename: str, data: bytes
) -> dict[str, Any]:
    """Add an image to the ad account's image library. Returns {"hash", "url"}: ad creatives use the hash
    (link_data.image_hash, or video_data.image_hash for a video's thumbnail)."""
    url = f"{GRAPH_URL}/{api_version}/{normalize_path(ad_account_id)}/adimages"
    body = await _post_upload(
        url, access_token=access_token, data={}, files={"filename": (filename, data)}, seconds=120.0
    )
    images = body.get("images") or {}
    first = next(iter(images.values()), None) if isinstance(images, dict) else None
    if not first or not first.get("hash"):
        raise PlatformError("upstream_error", f"Meta didn't return an image hash: {str(body)[:300]}")
    return {"hash": first["hash"], "url": first.get("url")}


async def upload_video(
    *, access_token: str, api_version: str, ad_account_id: str, filename: str, data: bytes, title: str
) -> str:
    """Add a video to the ad account's video library. Returns the video id; Meta then processes it."""
    url = f"{GRAPH_URL}/{api_version}/{normalize_path(ad_account_id)}/advideos"
    body = await _post_upload(
        url,
        access_token=access_token,
        data={"name": title[:100], "title": title[:100]},
        files={"source": (filename, data, "video/mp4")},
        seconds=600.0,
    )
    if not body.get("id"):
        raise PlatformError("upstream_error", f"Meta didn't return a video id: {str(body)[:300]}")
    return str(body["id"])


async def inspect(*, access_token: str, api_version: str, ad_account_id: str) -> dict[str, Any]:
    """What a token is and can do, for the Connectors page: {"me", "granted", "declined", "account"} with
    `account` = {"ok": True, ...fields} or {"ok": False, "error": message}. Raises auth_failed when Meta
    rejects the token itself."""
    me = await request(
        access_token=access_token, api_version=api_version, method="GET", path="me", params={"fields": "id,name"}
    )
    granted: list[str] = []
    declined: list[str] = []
    try:
        perms = await request(
            access_token=access_token,
            api_version=api_version,
            method="GET",
            path="me/permissions",
            params={"limit": 200},
            internal=True,
        )
        for p in perms.get("data") or []:
            (granted if p.get("status") == "granted" else declined).append(p.get("permission", ""))
    except PlatformError:
        pass  # Page tokens have no /me/permissions: leaves `granted` empty, which the caller reports
    try:
        acct = await request(
            access_token=access_token,
            api_version=api_version,
            method="GET",
            path=ad_account_id,
            params={"fields": "name,account_status,disable_reason,currency,funding_source_details"},
        )
        account: dict[str, Any] = {"ok": True, **acct}
    except PlatformError as exc:
        if exc.code == "auth_failed":
            raise
        account = {"ok": False, "error": exc.message}
    return {"me": me, "granted": sorted(granted), "declined": sorted(declined), "account": account}
