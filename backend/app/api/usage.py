from typing import Any

from fastapi import APIRouter

from app.api.deps import DB, CurrentWorkspace
from app.services import runs as run_svc

router = APIRouter(tags=["usage"])


@router.get("/workspaces/{workspace_id}/usage")
async def workspace_usage(ws: CurrentWorkspace, db: DB) -> dict[str, Any]:
    """Estimated spend for the whole workspace (list prices; see app/agent/catalog.py)."""
    return await run_svc.workspace_usage(db, ws.id)
