from typing import Any

from fastapi import APIRouter
from sqlalchemy import func, select

from app.api.deps import CurrentUser, DB, UsageRead
from app.db.models import Run
from app.services import credits as credits_svc
from app.services import runs as run_svc

router = APIRouter(tags=["usage"])


@router.get("/workspaces/{workspace_id}/usage")
async def workspace_usage(ws: UsageRead, user: CurrentUser, db: DB) -> dict[str, Any]:
    """Plan & usage for merchants: credits granted / used (no dollar amounts)."""
    raw = await run_svc.workspace_usage(db, ws.id)
    # Credits used for the allotment are keyed to this user (their runs), not the whole workspace.
    used_usd = float(
        await db.scalar(
            select(func.coalesce(func.sum(Run.usage["cost_usd"].as_float()), 0.0)).where(Run.created_by == user.id)
        )
        or 0
    )
    return credits_svc.merchant_workspace_usage(
        raw,
        granted=int(user.credits_granted or 0),
        used_usd_total=used_usd,
    )
