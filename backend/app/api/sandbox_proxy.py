"""Data proxy for code running in the sandbox.

The sandbox holds no platform credentials. Its SDK calls these endpoints with the
run's capability token; we look up the workspace, attach the real credentials, allow
reads only, and strip anything token-like from responses.
"""

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field

from app.api.deps import DB
from app.integrations.errors import PlatformError
from app.runtime import get_runtime
from app.services import platform_data, sandbox_tokens
from app.services.connectors import get_credentials
from app.services.sandbox_tokens import SandboxGrant

log = logging.getLogger("kluck.sandbox_proxy")
router = APIRouter(prefix="/sandbox/v1", tags=["sandbox"])


async def sandbox_grant(authorization: Annotated[str | None, Header()] = None) -> SandboxGrant:
    token = (authorization or "").removeprefix("Bearer ").strip()
    grant = await sandbox_tokens.resolve(get_runtime().redis, token) if token else None
    if grant is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            {
                "code": "invalid_token",
                "message": "Sandbox token is missing or expired (tokens last for one agent run).",
            },
        )
    return grant


Grant = Annotated[SandboxGrant, Depends(sandbox_grant)]


class ShopifyQueryIn(BaseModel):
    query: str = Field(min_length=1, max_length=50_000)
    variables: dict[str, Any] | None = None


class MetaRequestIn(BaseModel):
    method: str = "GET"
    path: str = Field(min_length=1, max_length=500)
    params: dict[str, Any] | None = None
    validate_only: bool = False  # dry-run a creation: Meta checks it and creates nothing


def _fail(exc: PlatformError) -> HTTPException:
    return HTTPException(exc.status, exc.as_dict())


@router.post("/shopify/graphql")
async def shopify_graphql(body: ShopifyQueryIn, grant: Grant, db: DB) -> dict[str, Any]:
    try:
        result = await platform_data.shopify_graphql(
            db, grant.workspace_id, query=body.query, variables=body.variables, allow_write=False
        )
    except PlatformError as exc:
        log.info("shopify read refused run=%s code=%s", grant.run_id, exc.code)
        raise _fail(exc) from None
    log.info("shopify read run=%s", grant.run_id)
    return {"data": result}


@router.post("/meta")
async def meta_request(body: MetaRequestIn, grant: Grant, db: DB) -> dict[str, Any]:
    try:
        result = await platform_data.meta_call(
            db,
            grant.workspace_id,
            method=body.method,
            path=body.path,
            params=body.params,
            allow_write=False,
            validate_only=body.validate_only,
        )
    except PlatformError as exc:
        log.info("meta read refused run=%s code=%s", grant.run_id, exc.code)
        raise _fail(exc) from None
    log.info("meta read run=%s path=%s", grant.run_id, body.path)
    return {"data": result}


@router.post("/meta/account")
async def meta_account(grant: Grant, db: DB) -> dict[str, Any]:
    """The connected ad account id (non-secret), so code doesn't have to guess it."""
    creds = await get_credentials(db, workspace_id=grant.workspace_id, provider="meta")
    if not creds:
        raise _fail(PlatformError("not_connected", "Meta isn't connected.", 409))
    return {"data": {"ad_account_id": creds["ad_account_id"]}}
