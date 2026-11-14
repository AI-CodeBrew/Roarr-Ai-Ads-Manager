"""Meta Facebook Login for Business (popup OAuth)."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)

GRAPH = "https://graph.facebook.com"
DIALOG = "https://www.facebook.com"


@dataclass
class PendingOAuth:
    access_token: str
    workspace_id: str
    user_id: str
    accounts: list[dict[str, str]]
    expires_at: float


_pending: dict[str, PendingOAuth] = {}


def oauth_redirect_uri() -> str:
    """Must exactly match a Valid OAuth Redirect URI in the Meta app."""
    base = get_settings().public_app_url.rstrip("/")
    return f"{base}/api/connectors/meta/callback"


def _sign(payload: str) -> str:
    secret = (get_settings().meta_app_secret or "dev").encode()
    return hmac.new(secret, payload.encode(), hashlib.sha256).hexdigest()[:32]


def make_state(*, workspace_id: str, user_id: str) -> str:
    nonce = secrets.token_urlsafe(12)
    exp = int(time.time()) + 600
    raw = f"{workspace_id}:{user_id}:{nonce}:{exp}"
    return f"{raw}.{_sign(raw)}"


def parse_state(state: str) -> tuple[str, str]:
    try:
        raw, sig = state.rsplit(".", 1)
    except ValueError as e:
        raise ValueError("Invalid state") from e
    if not hmac.compare_digest(sig, _sign(raw)):
        raise ValueError("Invalid state signature")
    workspace_id, user_id, _nonce, exp_s = raw.split(":", 3)
    if int(exp_s) < int(time.time()):
        raise ValueError("State expired")
    return workspace_id, user_id


def login_dialog_url(state: str) -> str:
    s = get_settings()
    if not s.meta_app_id or not s.meta_config_id:
        raise RuntimeError("META_APP_ID and META_CONFIG_ID must be set")
    version = s.meta_api_version
    params = {
        "client_id": s.meta_app_id,
        "redirect_uri": oauth_redirect_uri(),
        "state": state,
        "response_type": "code",
        "override_default_response_type": "true",
        "config_id": s.meta_config_id,
    }
    return f"{DIALOG}/{version}/dialog/oauth?{urlencode(params)}"


async def exchange_code(code: str) -> str:
    s = get_settings()
    if not s.meta_app_id or not s.meta_app_secret:
        raise RuntimeError("META_APP_ID and META_APP_SECRET must be set")
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.get(
            f"{GRAPH}/{s.meta_api_version}/oauth/access_token",
            params={
                "client_id": s.meta_app_id,
                "client_secret": s.meta_app_secret,
                "redirect_uri": oauth_redirect_uri(),
                "code": code,
            },
        )
        data = r.json()
        if r.status_code >= 400 or "access_token" not in data:
            raise RuntimeError(data.get("error", {}).get("message") or f"Token exchange failed ({r.status_code})")
        token = str(data["access_token"])

        # Prefer a long-lived token when Meta allows the exchange.
        long_r = await client.get(
            f"{GRAPH}/{s.meta_api_version}/oauth/access_token",
            params={
                "grant_type": "fb_exchange_token",
                "client_id": s.meta_app_id,
                "client_secret": s.meta_app_secret,
                "fb_exchange_token": token,
            },
        )
        long_data = long_r.json()
        if long_r.status_code < 400 and long_data.get("access_token"):
            return str(long_data["access_token"])
        return token


async def list_ad_accounts(access_token: str) -> list[dict[str, str]]:
    s = get_settings()
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.get(
            f"{GRAPH}/{s.meta_api_version}/me/adaccounts",
            params={
                "access_token": access_token,
                "fields": "id,account_id,name,account_status",
                "limit": "100",
            },
        )
        data = r.json()
        if r.status_code >= 400:
            raise RuntimeError(data.get("error", {}).get("message") or "Could not list ad accounts")
        out: list[dict[str, str]] = []
        for row in data.get("data") or []:
            aid = str(row.get("id") or "")
            if not aid:
                continue
            if not aid.startswith("act_"):
                aid = f"act_{aid}"
            out.append({"id": aid, "name": str(row.get("name") or aid)})
        return out


def store_pending(*, access_token: str, workspace_id: str, user_id: str, accounts: list[dict[str, str]]) -> str:
    _purge()
    pending_id = secrets.token_urlsafe(18)
    _pending[pending_id] = PendingOAuth(
        access_token=access_token,
        workspace_id=workspace_id,
        user_id=user_id,
        accounts=accounts,
        expires_at=time.time() + 600,
    )
    return pending_id


def take_pending(pending_id: str, *, workspace_id: str, user_id: str) -> PendingOAuth:
    _purge()
    item = _pending.pop(pending_id, None)
    if item is None or item.expires_at < time.time():
        raise KeyError("pending expired")
    if item.workspace_id != workspace_id or item.user_id != user_id:
        raise KeyError("pending mismatch")
    return item


def _purge() -> None:
    now = time.time()
    dead = [k for k, v in _pending.items() if v.expires_at < now]
    for k in dead:
        _pending.pop(k, None)


def popup_html(message: dict[str, Any]) -> str:
    """Close the OAuth popup and notify the opener."""
    payload = json.dumps(message)
    return f"""<!doctype html>
<html><head><title>Meta connect</title></head>
<body style="font-family:system-ui;padding:24px">
<p>Finishing Meta connect…</p>
<script>
(function () {{
  var msg = Object.assign({{ source: "roarr-meta-oauth" }}, {payload});
  try {{
    if (window.opener) window.opener.postMessage(msg, "*");
  }} catch (e) {{}}
  window.close();
  setTimeout(function () {{
    document.body.innerHTML = "<p>You can close this window and return to Roarr.</p>";
  }}, 400);
}})();
</script>
</body></html>"""
