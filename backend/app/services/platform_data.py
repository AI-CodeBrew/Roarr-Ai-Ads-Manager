"""Calls to merchant platforms on behalf of a workspace. Credentials never leave this layer.

Used by the sandbox data proxy (reads only) and by the approved write tools.
"""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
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
    return await shopify.graphql(
        shop_domain=creds["shop_domain"],
        access_token=creds["access_token"],
        api_version=get_settings().shopify_api_version,
        query=query,
        variables=variables,
    )


async def meta_call(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    method: str,
    path: str,
    params: dict[str, Any] | None,
    allow_write: bool,
) -> dict[str, Any]:
    method = method.upper()
    is_write = method in meta.WRITE_METHODS
    if is_write and not allow_write:
        raise PlatformError("write_requires_approval", META_WRITE_HINT, 403)
    if allow_write and not is_write:
        raise PlatformError("not_a_write", "meta_write is for POST/DELETE; read data from the sandbox instead.")
    meta.normalize_path(path)  # validate before touching credentials
    creds = await _creds(db, workspace_id, "meta")
    return await meta.request(
        access_token=creds["access_token"],
        api_version=get_settings().meta_api_version,
        method=method,
        path=path,
        params=params,
    )
