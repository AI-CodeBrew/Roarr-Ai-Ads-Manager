"""Meta Login for Business OAuth endpoints (popup)."""

from __future__ import annotations

import logging
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field

from app.api.deps import DB, CurrentUser, IntegrationsWrite
from app.config import get_settings
from app.services import connectors as connectors_svc
from app.services import meta_oauth as oauth

logger = logging.getLogger(__name__)

router = APIRouter(tags=["meta-oauth"])


@router.get("/workspaces/{workspace_id}/connectors/meta/oauth/start")
async def meta_oauth_start(ws: IntegrationsWrite, user: CurrentUser) -> RedirectResponse:
    s = get_settings()
    if not s.meta_app_id or not s.meta_app_secret:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Meta OAuth is not configured (META_APP_ID / META_APP_SECRET).",
        )
    if s.meta_oauth_use_config and not s.meta_config_id:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "META_CONFIG_ID is required when META_OAUTH_USE_CONFIG=true.",
        )
    state = oauth.make_state(workspace_id=str(ws.id), user_id=str(user.id))
    return RedirectResponse(oauth.login_dialog_url(state), status_code=302)


async def _save_meta(
    *,
    db: Any,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    access_token: str,
    ad_account_id: str,
    business_id: str | None = None,
    ad_account_name: str | None = None,
) -> dict[str, Any]:
    """Persist Meta creds; auto-resolve Page from the ad account (promote_pages)."""
    pages = await oauth.list_promote_pages(access_token, ad_account_id)
    page_id = pages[0]["id"] if pages else None
    payload: dict[str, Any] = {"access_token": access_token, "ad_account_id": ad_account_id}
    if business_id:
        payload["business_id"] = business_id
    if page_id:
        payload["page_id"] = page_id
    if ad_account_name:
        payload["ad_account_name"] = ad_account_name.strip()
    return await connectors_svc.save_credentials(
        db,
        workspace_id=workspace_id,
        user_id=user_id,
        provider="meta",
        payload=payload,
    )


@router.get("/connectors/meta/callback")
async def meta_oauth_callback(
    db: DB,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    error_description: str | None = Query(None, alias="error_description"),
) -> HTMLResponse:
    if error:
        return HTMLResponse(
            oauth.popup_html({"ok": False, "error": error_description or error}),
            status_code=200,
        )
    if not code or not state:
        return HTMLResponse(oauth.popup_html({"ok": False, "error": "Missing code or state"}), status_code=200)

    try:
        workspace_id, user_id = oauth.parse_state(state)
    except ValueError as e:
        return HTMLResponse(oauth.popup_html({"ok": False, "error": str(e)}), status_code=200)

    try:
        token = await oauth.exchange_code(code)
        businesses, accounts = await oauth.discover_meta_assets(token)
    except Exception as e:
        logger.exception("meta oauth failed")
        return HTMLResponse(oauth.popup_html({"ok": False, "error": str(e)}), status_code=200)

    if not accounts and not businesses:
        return HTMLResponse(
            oauth.popup_html(
                {
                    "ok": False,
                    "error": (
                        "No Business portfolio or ad accounts returned. Create a Business in Meta, then try again."
                    ),
                }
            ),
            status_code=200,
        )

    # Always return to Roarr picker (portfolio → ad account / create). Never auto-connect,
    # and never ask for Pages here — Pages are resolved from the chosen ad account.
    pending_id = oauth.store_pending(
        access_token=token,
        workspace_id=workspace_id,
        user_id=user_id,
        accounts=accounts,
        businesses=businesses,
    )
    return HTMLResponse(
        oauth.popup_html(
            {
                "ok": True,
                "connected": False,
                "pending_id": pending_id,
                "businesses": businesses,
                "accounts": accounts,
            }
        ),
        status_code=200,
    )


class MetaOAuthCompleteIn(BaseModel):
    pending_id: str = Field(min_length=8)
    ad_account_id: str
    business_id: str | None = None


@router.post("/workspaces/{workspace_id}/connectors/meta/oauth/complete")
async def meta_oauth_complete(
    body: MetaOAuthCompleteIn, ws: IntegrationsWrite, user: CurrentUser, db: DB
) -> dict[str, Any]:
    try:
        pending = oauth.peek_pending(body.pending_id, workspace_id=str(ws.id), user_id=str(user.id))
    except KeyError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "OAuth session expired. Connect again.") from None

    allowed = {a["id"] for a in pending.accounts}
    account_id = body.ad_account_id.strip()
    if not account_id.startswith("act_"):
        account_id = f"act_{account_id}"
    if account_id not in allowed:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That ad account was not part of this login.")

    account = next(a for a in pending.accounts if a["id"] == account_id)
    business_id = (body.business_id or account.get("business_id") or "").strip() or None
    if business_id and pending.businesses and business_id not in {b["id"] for b in pending.businesses}:
        # Allow business_id from the account row even if businesses list was empty.
        if account.get("business_id") != business_id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "That Business portfolio was not part of this login.")

    try:
        saved = await _save_meta(
            db=db,
            workspace_id=ws.id,
            user_id=user.id,
            access_token=pending.access_token,
            ad_account_id=account_id,
            business_id=business_id,
            ad_account_name=str(account.get("name") or "").strip() or None,
        )
    except connectors_svc.ConnectorCheckError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, {"fields": {e.field: e.message}}) from None

    # Only consume the pending session after a successful save.
    try:
        oauth.take_pending(body.pending_id, workspace_id=str(ws.id), user_id=str(user.id))
    except KeyError:
        pass
    return saved
