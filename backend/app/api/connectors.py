from typing import Any

from fastapi import APIRouter, HTTPException, status
from pydantic import ValidationError

from app.api.deps import DB, CurrentUser, IntegrationsRead, IntegrationsWrite
from app.services import connectors as svc

router = APIRouter(prefix="/workspaces/{workspace_id}/connectors", tags=["connectors"])


def _provider(provider: str) -> str:
    if provider not in svc.PROVIDERS:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown connector")
    return provider


@router.get("")
async def list_connectors(ws: IntegrationsRead, db: DB) -> list[dict[str, Any]]:
    return await svc.list_connectors(db, ws.id)


@router.put("/{provider}")
async def save_connector(
    provider: str, body: dict[str, Any], ws: IntegrationsWrite, user: CurrentUser, db: DB
) -> dict[str, Any]:
    try:
        return await svc.save_credentials(
            db, workspace_id=ws.id, user_id=user.id, provider=_provider(provider), payload=body
        )
    except svc.ConnectorCheckError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, {"fields": {exc.field: exc.message}}) from None
    except ValidationError as exc:
        errors = {str(e["loc"][0]) if e["loc"] else "_": e["msg"].removeprefix("Value error, ") for e in exc.errors()}
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, {"fields": errors}) from None


@router.post("/{provider}/check")
async def check_connector(provider: str, ws: IntegrationsWrite, db: DB) -> dict[str, Any]:
    """Check the saved token with the platform again and refresh its status and warnings."""
    result = await svc.recheck(db, workspace_id=ws.id, provider=_provider(provider))
    if result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not connected")
    return result


@router.delete("/{provider}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_connector(provider: str, ws: IntegrationsWrite, db: DB) -> None:
    await svc.delete_credentials(db, workspace_id=ws.id, provider=_provider(provider))
