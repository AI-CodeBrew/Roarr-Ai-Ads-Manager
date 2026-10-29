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


async def request(
    *, access_token: str, api_version: str, method: str, path: str, params: dict[str, Any] | None = None
) -> dict[str, Any]:
    method = method.upper()
    if method not in {"GET", *WRITE_METHODS}:
        raise PlatformError("invalid_method", "Method must be GET, POST or DELETE")
    clean = {k: v for k, v in (params or {}).items() if k not in ("access_token", "appsecret_proof")}
    flat = {k: _encode(v) for k, v in clean.items()}
    url = f"{GRAPH_URL}/{api_version}/{normalize_path(path)}"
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
        code = err.get("code")
        message = redact(err.get("message") or f"Meta returned {r.status_code}", access_token)
        if code == 190 or r.status_code == 401:
            raise PlatformError(
                "auth_failed",
                "Meta rejected the access token (expired or revoked). The merchant "
                "needs to update it on the Connectors page.",
                401,
            )
        if code in (4, 17, 32, 613, 80000, 80003, 80004):
            raise PlatformError("rate_limited", f"Meta rate limit: {message}", 429, retryable=True)
        raise PlatformError("upstream_error", f"Meta error {code or r.status_code}: {message}", 400)
    return redact(body, access_token)
