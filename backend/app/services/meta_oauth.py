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
    businesses: list[dict[str, str]]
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


_ADS_SCOPES = (
    "ads_read",
    "ads_management",
    "business_management",
    "pages_show_list",
    "pages_read_engagement",
    "pages_manage_ads",
    "public_profile",
)


def login_dialog_url(state: str) -> str:
    s = get_settings()
    if not s.meta_app_id:
        raise RuntimeError("META_APP_ID must be set")
    version = s.meta_api_version
    params: dict[str, str] = {
        "client_id": s.meta_app_id,
        "redirect_uri": oauth_redirect_uri(),
        "state": state,
        "response_type": "code",
        "auth_type": "rerequest",
        "scope": ",".join(_ADS_SCOPES),
    }
    # Login for Business (config_id) is optional. Until App Review Advanced Access,
    # classic Facebook Login + scopes is what actually grants ads_* on developer tokens.
    if s.meta_oauth_use_config:
        if not s.meta_config_id:
            raise RuntimeError("META_CONFIG_ID must be set when META_OAUTH_USE_CONFIG=true")
        params["config_id"] = s.meta_config_id
        params["override_default_response_type"] = "true"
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


def _normalize_accounts(rows: list[Any], *, business_id: str | None = None) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        aid = str(row.get("id") or row.get("account_id") or "")
        if not aid:
            continue
        if not aid.startswith("act_"):
            aid = f"act_{aid}"
        if aid in seen:
            continue
        seen.add(aid)
        item = {"id": aid, "name": str(row.get("name") or aid)}
        if business_id:
            item["business_id"] = business_id
        out.append(item)
    return out


async def _graph_get(client: httpx.AsyncClient, path: str, access_token: str, **params: str) -> dict[str, Any]:
    s = get_settings()
    r = await client.get(
        f"{GRAPH}/{s.meta_api_version}/{path.lstrip('/')}",
        params={"access_token": access_token, **params},
    )
    data = r.json()
    if not isinstance(data, dict):
        return {"error": {"message": "Unexpected Graph response"}, "_status": r.status_code}
    data["_status"] = r.status_code
    return data


async def list_businesses(access_token: str) -> list[dict[str, str]]:
    """Business portfolios the user can access."""
    async with httpx.AsyncClient(timeout=30) as client:
        data = await _graph_get(client, "me/businesses", access_token, fields="id,name", limit="50")
        if data.get("_status", 500) >= 400:
            return []
        out: list[dict[str, str]] = []
        for row in data.get("data") or []:
            if not isinstance(row, dict) or not row.get("id"):
                continue
            out.append({"id": str(row["id"]), "name": str(row.get("name") or row["id"])})
        return out


async def list_promote_pages(access_token: str, ad_account_id: str) -> list[dict[str, str]]:
    """Pages already linked to an ad account — no separate Page picker needed."""
    account = ad_account_id if ad_account_id.startswith("act_") else f"act_{ad_account_id}"
    async with httpx.AsyncClient(timeout=30) as client:
        data = await _graph_get(
            client, f"{account}/promote_pages", access_token, fields="id,name", limit="50"
        )
        if data.get("_status", 500) >= 400:
            return []
        out: list[dict[str, str]] = []
        for row in data.get("data") or []:
            if not isinstance(row, dict) or not row.get("id"):
                continue
            out.append({"id": str(row["id"]), "name": str(row.get("name") or row["id"])})
        return out


async def discover_meta_assets(access_token: str) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Return (businesses, ad_accounts). Accounts include business_id when known.

    Pages are not listed here — they are resolved from the chosen ad account via promote_pages.
    """
    async with httpx.AsyncClient(timeout=30) as client:
        errors: list[str] = []
        accounts: list[dict[str, str]] = []
        seen: set[str] = set()

        def _add(rows: list[dict[str, str]]) -> None:
            for a in rows:
                if a["id"] in seen:
                    continue
                seen.add(a["id"])
                accounts.append(a)

        businesses_raw = await _graph_get(client, "me/businesses", access_token, fields="id,name", limit="50")
        businesses: list[dict[str, str]] = []
        if businesses_raw.get("_status", 500) < 400:
            for biz in businesses_raw.get("data") or []:
                if not isinstance(biz, dict) or not biz.get("id"):
                    continue
                bid = str(biz["id"])
                businesses.append({"id": bid, "name": str(biz.get("name") or bid)})
                for edge in ("owned_ad_accounts", "client_ad_accounts", "assigned_ad_accounts"):
                    data = await _graph_get(
                        client,
                        f"{bid}/{edge}",
                        access_token,
                        fields="id,account_id,name,account_status",
                        limit="100",
                    )
                    if data.get("_status", 500) < 400:
                        _add(_normalize_accounts(list(data.get("data") or []), business_id=bid))
                    else:
                        msg = (data.get("error") or {}).get("message")
                        if msg:
                            errors.append(f"{bid}/{edge}: {msg}")
        else:
            errors.append(
                f"me/businesses: {(businesses_raw.get('error') or {}).get('message') or businesses_raw.get('_status')}"
            )

        # Also pull user-level ad accounts (may lack business_id).
        for path in ("me/adaccounts", "me/assigned_ad_accounts"):
            data = await _graph_get(
                client,
                path,
                access_token,
                fields="id,account_id,name,account_status,business{id,name}",
                limit="100",
            )
            if data.get("_status", 500) < 400:
                for row in data.get("data") or []:
                    if not isinstance(row, dict):
                        continue
                    biz = row.get("business") if isinstance(row.get("business"), dict) else None
                    bid = str(biz["id"]) if biz and biz.get("id") else None
                    if bid and not any(b["id"] == bid for b in businesses):
                        businesses.append({"id": bid, "name": str(biz.get("name") or bid)})
                    _add(_normalize_accounts([row], business_id=bid))
            else:
                errors.append(f"{path}: {(data.get('error') or {}).get('message') or data.get('_status')}")

        # Portfolio with no ad accounts yet is OK — connect UI can create one via the API.
        if accounts or businesses:
            return businesses, accounts

        perms = await _graph_get(client, "me/permissions", access_token)
        granted = []
        if perms.get("_status", 500) < 400:
            granted = [
                str(p.get("permission"))
                for p in (perms.get("data") or [])
                if isinstance(p, dict) and p.get("status") == "granted"
            ]

        hint = (
            "Meta logged you in but did not grant ad-account access to this token. "
            "If this Facebook user is not an Admin/Developer/Tester on the app, ads permissions "
            "stay Standard Access until App Review is approved — add them under App roles, or finish review. "
            "Also confirm an Ad account was selected in the Meta popup."
        )
        if granted:
            hint += f" Granted scopes: {', '.join(granted)}."
        if errors:
            hint += f" Details: {errors[0]}"
        raise RuntimeError(hint)


async def create_ad_account(
    access_token: str,
    *,
    business_id: str,
    name: str,
    currency: str = "USD",
    timezone_id: int = 1,
) -> dict[str, str]:
    """Create an ad account on a Business portfolio (POST /{business-id}/adaccount).

    Caller must be a Business admin. Meta caps API-created accounts (often ~5).
    """
    s = get_settings()
    payload = {
        "name": name.strip()[:100] or "Roarr ad account",
        "currency": currency.strip().upper() or "USD",
        "timezone_id": str(int(timezone_id)),
        "end_advertiser": "NONE",
        "media_agency": "NONE",
        "partner": "NONE",
        "access_token": access_token,
    }
    async with httpx.AsyncClient(timeout=60) as client:
        r = await client.post(
            f"{GRAPH}/{s.meta_api_version}/{business_id}/adaccount",
            data=payload,
        )
        data = r.json() if r.content else {}
        if r.status_code >= 400 or not isinstance(data, dict):
            err = (data.get("error") or {}) if isinstance(data, dict) else {}
            msg = err.get("error_user_msg") or err.get("message") or f"Create ad account failed ({r.status_code})"
            raise RuntimeError(msg)
        aid = str(data.get("id") or "")
        if not aid:
            raise RuntimeError("Meta created the ad account but returned no id.")
        if not aid.startswith("act_"):
            aid = f"act_{aid}"
        return {
            "id": aid,
            "name": name.strip()[:100] or "Roarr ad account",
            "business_id": business_id,
        }


async def list_ad_accounts(access_token: str) -> list[dict[str, str]]:
    """Discover ad accounts (compat helper). Prefer discover_meta_assets for connect."""
    _businesses, accounts = await discover_meta_assets(access_token)
    return accounts


def store_pending(
    *,
    access_token: str,
    workspace_id: str,
    user_id: str,
    accounts: list[dict[str, str]],
    businesses: list[dict[str, str]] | None = None,
) -> str:
    _purge()
    pending_id = secrets.token_urlsafe(18)
    _pending[pending_id] = PendingOAuth(
        access_token=access_token,
        workspace_id=workspace_id,
        user_id=user_id,
        accounts=accounts,
        businesses=businesses or [],
        expires_at=time.time() + 600,
    )
    return pending_id


def peek_pending(pending_id: str, *, workspace_id: str, user_id: str) -> PendingOAuth:
    _purge()
    item = _pending.get(pending_id)
    if item is None or item.expires_at < time.time():
        raise KeyError("pending expired")
    if item.workspace_id != workspace_id or item.user_id != user_id:
        raise KeyError("pending mismatch")
    return item


def take_pending(pending_id: str, *, workspace_id: str, user_id: str) -> PendingOAuth:
    item = peek_pending(pending_id, workspace_id=workspace_id, user_id=user_id)
    _pending.pop(pending_id, None)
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
