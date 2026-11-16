"""Platform admin: separate env login, pending signups, active users, usage."""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, Field

from app.api.deps import DB
from app.config import get_settings
from app.services import admin_auth
from app.services import platform_admin as admin_svc

router = APIRouter(prefix="/admin", tags=["admin"])


def _set_admin_cookie(response: Response, token: str) -> None:
    s = get_settings()
    response.set_cookie(
        s.admin_session_cookie_name,
        token,
        max_age=s.admin_session_ttl_days * 86400,
        httponly=True,
        samesite="lax",
        secure=s.cookie_secure,
        path="/",
    )


def _clear_admin_cookie(response: Response) -> None:
    s = get_settings()
    response.delete_cookie(s.admin_session_cookie_name, path="/")


def require_admin_session(request: Request) -> None:
    token = request.cookies.get(get_settings().admin_session_cookie_name)
    if not admin_auth.admin_token_valid(token):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Admin login required")


AdminSession = Annotated[None, Depends(require_admin_session)]


class AdminLoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class ApprovalIn(BaseModel):
    status: Literal["approved", "rejected"]


@router.get("/session")
async def admin_session(request: Request) -> dict[str, Any]:
    s = get_settings()
    token = request.cookies.get(s.admin_session_cookie_name)
    ok = admin_auth.admin_token_valid(token)
    return {
        "authenticated": ok,
        "email": s.platform_admin_email if ok else None,
        "configured": admin_auth.admin_configured(),
    }


@router.post("/login")
async def admin_login(body: AdminLoginIn, response: Response) -> dict[str, Any]:
    if not admin_auth.admin_configured():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Admin login is not configured")
    if not admin_auth.verify_credentials(body.email, body.password):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    _set_admin_cookie(response, admin_auth.issue_admin_token())
    return {"ok": True, "email": get_settings().platform_admin_email}


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def admin_logout(response: Response) -> None:
    _clear_admin_cookie(response)


@router.get("/overview")
async def overview(_: AdminSession, db: DB) -> dict[str, Any]:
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
async def set_approval(user_id: uuid.UUID, body: ApprovalIn, _: AdminSession, db: DB) -> dict[str, Any]:
    try:
        user = await admin_svc.set_approval(db, user_id, body.status)
    except LookupError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found") from None
    return admin_svc.user_card(user)
