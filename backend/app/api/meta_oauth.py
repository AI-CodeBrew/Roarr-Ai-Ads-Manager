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
        accounts = await oauth.list_ad_accounts(token)
    except Exception as e:
        logger.exception("meta oauth failed")
        return HTMLResponse(oauth.popup_html({"ok": False, "error": str(e)}), status_code=200)

    if not accounts:
        return HTMLResponse(
            oauth.popup_html(
                {
                    "ok": False,
                    "error": "No ad accounts returned. Make sure this Facebook user can access an ad account in Business Manager.",
                }
            ),
            status_code=200,
        )

    if len(accounts) == 1:
        try:
            await connectors_svc.save_credentials(
                db,
                workspace_id=uuid.UUID(workspace_id),
                user_id=uuid.UUID(user_id),
                provider="meta",
                payload={"access_token": token, "ad_account_id": accounts[0]["id"]},
            )
        except connectors_svc.ConnectorCheckError as e:
            return HTMLResponse(oauth.popup_html({"ok": False, "error": e.message}), status_code=200)
        except Exception as e:
            logger.exception("meta oauth save failed")
            return HTMLResponse(oauth.popup_html({"ok": False, "error": str(e)}), status_code=200)
        return HTMLResponse(
            oauth.popup_html({"ok": True, "connected": True, "account": accounts[0]}),
            status_code=200,
        )

    pending_id = oauth.store_pending(
        access_token=token, workspace_id=workspace_id, user_id=user_id, accounts=accounts
    )
    return HTMLResponse(
        oauth.popup_html({"ok": True, "connected": False, "pending_id": pending_id, "accounts": accounts}),
        status_code=200,
    )


class MetaOAuthCompleteIn(BaseModel):
    pending_id: str = Field(min_length=8)
    ad_account_id: str


@router.post("/workspaces/{workspace_id}/connectors/meta/oauth/complete")
async def meta_oauth_complete(
    body: MetaOAuthCompleteIn, ws: IntegrationsWrite, user: CurrentUser, db: DB
) -> dict[str, Any]:
    try:
        pending = oauth.take_pending(body.pending_id, workspace_id=str(ws.id), user_id=str(user.id))
    except KeyError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "OAuth session expired. Connect again.") from None

    allowed = {a["id"] for a in pending.accounts}
    account_id = body.ad_account_id.strip()
    if not account_id.startswith("act_"):
        account_id = f"act_{account_id}"
    if account_id not in allowed:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That ad account was not part of this login.")

    try:
        return await connectors_svc.save_credentials(
            db,
            workspace_id=ws.id,
            user_id=user.id,
            provider="meta",
            payload={"access_token": pending.access_token, "ad_account_id": account_id},
        )
    except connectors_svc.ConnectorCheckError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, {"fields": {e.field: e.message}}) from None
