"""Calls to merchant platforms on behalf of a workspace. Credentials never leave this layer.

Used by the sandbox data proxy (reads only) and by the approved write tools.
"""

import re
import uuid
from typing import Any

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import ConnectorCredential
from app.db.session import SessionLocal
from app.integrations.errors import PlatformError
from app.integrations.meta import client as meta
from app.integrations.shopify import client as shopify
from app.services.connectors import get_credentials

SHOPIFY_WRITE_HINT = (
    "This is a mutation. Changes to the store need the merchant's approval: call the `shopify_write` tool "
    "with this mutation, its variables and a one-line reason."
)
META_WRITE_HINT = (
    "This changes the ad account. It needs the merchant's approval: call the `meta_write` tool with the "
    "method, path, params and a one-line reason."
)


NEEDS_RECONNECT = "needs_reconnect"


async def mark_status(workspace_id: uuid.UUID, provider: str, status: str) -> None:
    """Record a connector's health (its own session: the caller's transaction may be rolled back)."""
    async with SessionLocal() as db:
        await db.execute(
            update(ConnectorCredential)
            .where(
                ConnectorCredential.workspace_id == workspace_id,
                ConnectorCredential.provider == provider,
                ConnectorCredential.status != status,
            )
            .values(status=status)
        )
        await db.commit()


async def _watch(workspace_id: uuid.UUID, provider: str, exc: PlatformError) -> None:
    """A rejected token means the connector needs reconnecting: show that instead of "connected"."""
    if exc.code == "auth_failed":
        await mark_status(workspace_id, provider, NEEDS_RECONNECT)


async def _creds(db: AsyncSession, workspace_id: uuid.UUID, provider: str) -> dict[str, Any]:
    creds = await get_credentials(db, workspace_id=workspace_id, provider=provider)
    if not creds:
        name = {"shopify": "Shopify", "meta": "Meta"}[provider]
        raise PlatformError(
            "not_connected", f"{name} isn't connected. The merchant can connect it on the Connectors page.", 409
        )
    return creds


async def shopify_graphql(
    db: AsyncSession, workspace_id: uuid.UUID, *, query: str, variables: dict[str, Any] | None, allow_write: bool
) -> dict[str, Any]:
    mutation = shopify.is_mutation(query)
    if mutation and not allow_write:
        raise PlatformError("write_requires_approval", SHOPIFY_WRITE_HINT, 403)
    if allow_write and not mutation:
        raise PlatformError("not_a_mutation", "shopify_write is for mutations; read data from the sandbox instead.")
    creds = await _creds(db, workspace_id, "shopify")
    try:
        return await shopify.graphql(
            shop_domain=creds["shop_domain"],
            access_token=creds["access_token"],
            api_version=get_settings().shopify_api_version,
            query=query,
            variables=variables,
        )
    except PlatformError as exc:
        await _watch(workspace_id, "shopify", exc)
        raise


# Creations Meta can check without creating anything (execution_options=["validate_only"]).
VALIDATABLE = re.compile(r"^act_\d+/(campaigns|adsets|adcreatives|ads)$")


async def meta_call(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    method: str,
    path: str,
    params: dict[str, Any] | None,
    allow_write: bool,
    validate_only: bool = False,
) -> dict[str, Any]:
    """`validate_only`: a dry run of creating a campaign, ad set, creative or ad. Meta checks every field
    and creates nothing, so it's allowed without approval (only on those four edges, where Meta honours
    the flag)."""
    method = method.upper()
    is_write = method in meta.WRITE_METHODS
    if validate_only:
        if method != "POST" or not VALIDATABLE.match(meta.normalize_path(path)):
            raise PlatformError(
                "invalid_validation",
                "validate works on POST act_<id>/campaigns, adsets, adcreatives or ads only.",
            )
        params = {**(params or {}), "execution_options": ["validate_only"]}
        is_write = False
    if is_write and not allow_write:
        raise PlatformError("write_requires_approval", META_WRITE_HINT, 403)
    if allow_write and not is_write and not validate_only:
        raise PlatformError("not_a_write", "meta_write is for POST/DELETE; read data from the sandbox instead.")
    meta.normalize_path(path)  # validate before touching credentials
    creds = await _creds(db, workspace_id, "meta")
    try:
        return await meta.request(
            access_token=creds["access_token"],
            api_version=get_settings().meta_api_version,
            method=method,
            path=path,
            params=params,
        )
    except PlatformError as exc:
        await _watch(workspace_id, "meta", exc)
        raise


async def meta_upload(
    db: AsyncSession, workspace_id: uuid.UUID, *, kind: str, filename: str, data: bytes, title: str
) -> dict[str, Any]:
    """Upload an image or video to the connected ad account's library: {"ad_account_id", "hash"/"url"} for an
    image, {"ad_account_id", "video_id"} for a video."""
    creds = await _creds(db, workspace_id, "meta")
    account, version = creds["ad_account_id"], get_settings().meta_api_version
    try:
        if kind == "image":
            img = await meta.upload_image(
                access_token=creds["access_token"],
                api_version=version,
                ad_account_id=account,
                filename=filename,
                data=data,
            )
            return {"ad_account_id": account, **img}
        video_id = await meta.upload_video(
            access_token=creds["access_token"],
            api_version=version,
            ad_account_id=account,
            filename=filename,
            data=data,
            title=title,
        )
        return {"ad_account_id": account, "video_id": video_id}
    except PlatformError as exc:
        await _watch(workspace_id, "meta", exc)
        raise
