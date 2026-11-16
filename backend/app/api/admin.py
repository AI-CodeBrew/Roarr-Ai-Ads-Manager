"""Platform admin: separate env login, dashboard, pending, user management."""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, EmailStr, Field

from app.api.deps import DB
from app.config import get_settings
from app.services import admin_auth
from app.services import platform_admin as admin_svc
from app.services.accounts import EmailTakenError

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


class ActiveIn(BaseModel):
    active: bool


class CreateUserIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str | None = Field(default=None, min_length=8, max_length=200)
    credits_granted: int | None = Field(default=None, ge=0, le=10_000_000)


class ResetPasswordIn(BaseModel):
    password: str | None = Field(default=None, min_length=8, max_length=200)


class UpdateUserIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    email: EmailStr | None = None
    is_active: bool | None = None
    approval_status: Literal["approved", "rejected", "pending"] | None = None
    credits_granted: int | None = Field(default=None, ge=0, le=10_000_000)


class GrantCreditsIn(BaseModel):
    amount: int = Field(..., ge=-10_000_000, le=10_000_000)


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


@router.get("/dashboard")
async def dashboard(_: AdminSession, db: DB) -> dict[str, Any]:
    return await admin_svc.dashboard_stats(db)


@router.get("/pending")
async def pending(_: AdminSession, db: DB) -> dict[str, Any]:
    rows = await admin_svc.list_pending(db)
    return {"pending": rows, "count": len(rows)}


@router.get("/users")
async def users(
    _: AdminSession,
    db: DB,
    status_filter: str | None = Query(default=None, alias="status"),
) -> dict[str, Any]:
    rows = await admin_svc.list_users(db, status=status_filter)
    return {"users": rows, "count": len(rows)}


@router.post("/users", status_code=status.HTTP_201_CREATED)
async def create_user(body: CreateUserIn, _: AdminSession, db: DB) -> dict[str, Any]:
    try:
        user, plain = await admin_svc.create_user(
            db,
            name=body.name,
            email=body.email,
            password=body.password,
            credits_granted=body.credits_granted,
        )
    except EmailTakenError:
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists") from None
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from None
    return {**admin_svc.user_card(user), "password": plain}


@router.get("/users/{user_id}")
async def get_user(user_id: uuid.UUID, _: AdminSession, db: DB) -> dict[str, Any]:
    try:
        return await admin_svc.get_user(db, user_id)
    except LookupError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found") from None


@router.patch("/users/{user_id}")
async def update_user(user_id: uuid.UUID, body: UpdateUserIn, _: AdminSession, db: DB) -> dict[str, Any]:
    try:
        await admin_svc.update_user(
            db,
            user_id,
            name=body.name,
            email=str(body.email) if body.email is not None else None,
            is_active=body.is_active,
            approval_status=body.approval_status,
            credits_granted=body.credits_granted,
        )
        return await admin_svc.get_user(db, user_id)
    except LookupError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found") from None
    except EmailTakenError:
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists") from None
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from None


@router.post("/users/{user_id}/credits")
async def grant_credits(user_id: uuid.UUID, body: GrantCreditsIn, _: AdminSession, db: DB) -> dict[str, Any]:
    try:
        await admin_svc.grant_credits(db, user_id, body.amount)
        return await admin_svc.get_user(db, user_id)
    except LookupError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found") from None
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from None


@router.post("/users/{user_id}/approval")
async def set_approval(user_id: uuid.UUID, body: ApprovalIn, _: AdminSession, db: DB) -> dict[str, Any]:
    try:
        user = await admin_svc.set_approval(db, user_id, body.status)
    except LookupError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found") from None
    return admin_svc.user_card(user)


@router.patch("/users/{user_id}/active")
async def set_active(user_id: uuid.UUID, body: ActiveIn, _: AdminSession, db: DB) -> dict[str, Any]:
    try:
        user = await admin_svc.set_active(db, user_id, body.active)
    except LookupError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found") from None
    return admin_svc.user_card(user)


@router.post("/users/{user_id}/reset-password")
async def reset_password(user_id: uuid.UUID, body: ResetPasswordIn, _: AdminSession, db: DB) -> dict[str, Any]:
    try:
        user, plain = await admin_svc.reset_password(db, user_id, body.password)
    except LookupError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found") from None
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from None
    return {**admin_svc.user_card(user), "password": plain}


# Back-compat: old single overview payload (prefer /dashboard + /users + /pending).
@router.get("/overview")
async def overview(_: AdminSession, db: DB) -> dict[str, Any]:
    dash = await admin_svc.dashboard_stats(db)
    users = await admin_svc.list_users(db, status="active")
    pending = await admin_svc.list_pending(db)
    return {"pending": pending, "users": users, "counts": dash["counts"]}
