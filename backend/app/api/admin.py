"""Platform admin: pending signups, active users, usage overview."""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from app.api.deps import DB, CurrentUser
from app.db.models import User
from app.services import platform_admin as admin_svc

router = APIRouter(prefix="/admin", tags=["admin"])


async def require_platform_admin(user: CurrentUser) -> User:
    if not admin_svc.is_platform_admin(user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Platform admin access required")
    return user


PlatformAdmin = Annotated[User, Depends(require_platform_admin)]


class ApprovalIn(BaseModel):
    status: Literal["approved", "rejected"]


@router.get("/overview")
async def overview(_: PlatformAdmin, db: DB) -> dict[str, Any]:
    pending = await admin_svc.list_pending(db)
    users = await admin_svc.list_users_with_usage(db)
    return {
        "pending": pending,
        "users": users,
        "counts": {
            "pending": len(pending),
            "active": len(users),
            "runs_30d": sum(u["runs_30d"] for u in users),
            "cost_usd_30d": round(sum(u["cost_usd_30d"] for u in users), 4),
        },
    }


@router.post("/users/{user_id}/approval")
async def set_approval(user_id: uuid.UUID, body: ApprovalIn, _: PlatformAdmin, db: DB) -> dict[str, Any]:
    try:
        user = await admin_svc.set_approval(db, user_id, body.status)
    except LookupError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found") from None
    return admin_svc.user_card(user)
