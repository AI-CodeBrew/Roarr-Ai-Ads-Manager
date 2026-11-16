from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, Field, model_validator
from sqlalchemy import select

from app.api.deps import DB, CurrentUser
from app.config import get_settings
from app.db.models import Organization, OrganizationMember, User, Workspace, WorkspaceMember
from app.services import accounts
from app.services.permissions import effective
from app.services.platform_admin import is_platform_admin
from app.services.security import hash_password, verify_password

router = APIRouter(tags=["auth"])


class SignUpIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=200)
    confirm_password: str

    @model_validator(mode="after")
    def _match(self) -> "SignUpIn":
        if not self.name.strip():
            raise ValueError("Name is required")
        if self.password != self.confirm_password:
            raise ValueError("Passwords do not match")
        return self


class LoginIn(BaseModel):
    email: EmailStr
    password: str


def _set_cookie(response: Response, token: str) -> None:
    s = get_settings()
    response.set_cookie(
        s.session_cookie_name,
        token,
        max_age=s.session_ttl_days * 86400,
        httponly=True,
        samesite="lax",
        secure=s.cookie_secure,
        path="/",
    )


async def me_payload(db: DB, user: User) -> dict[str, Any]:
    orgs = (
        await db.execute(
            select(Organization, OrganizationMember.role)
            .join(OrganizationMember, OrganizationMember.organization_id == Organization.id)
            .where(OrganizationMember.user_id == user.id)
            .order_by(Organization.created_at)
        )
    ).all()
    workspaces = (
        await db.execute(
            select(Workspace, WorkspaceMember.role, WorkspaceMember.permissions)
            .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
            .where(WorkspaceMember.user_id == user.id)
            .order_by(Workspace.created_at)
        )
    ).all()
    return {
        "user": {
            "id": str(user.id),
            "name": user.name,
            "email": user.email,
            "is_platform_admin": is_platform_admin(user),
        },
        "organizations": [{"id": str(o.id), "name": o.name, "role": r} for o, r in orgs],
        "workspaces": [
            {
                "id": str(w.id),
                "name": w.name,
                "organization_id": str(w.organization_id),
                "role": r,
                "permissions": effective(r, p),
            }
            for w, r, p in workspaces
        ],
    }


@router.post("/auth/signup", status_code=status.HTTP_201_CREATED)
async def signup(body: SignUpIn, response: Response, db: DB) -> dict[str, Any]:
    try:
        result = await accounts.sign_up(db, name=body.name, email=body.email, password=body.password)
    except accounts.EmailTakenError:
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists") from None
    if result.user.approval_status != "approved":
        # Pending: no cookie — they cannot use the product until a platform admin approves.
        return {
            "status": "pending",
            "message": "Your account is awaiting admin approval. You'll be able to log in once it's approved.",
            "email": result.user.email,
        }
    _set_cookie(response, await accounts.create_session(db, result.user.id))
    return await me_payload(db, result.user)


@router.post("/auth/login")
async def login(body: LoginIn, response: Response, db: DB) -> dict[str, Any]:
    try:
        user = await accounts.authenticate(db, email=body.email, password=body.password)
    except accounts.DeactivatedError:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "This account has been deactivated. Ask your workspace admin to turn it back on."
        ) from None
    except accounts.PendingApprovalError:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Your account is awaiting admin approval. You'll be able to log in once it's approved.",
        ) from None
    except accounts.RejectedError:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "This signup request was not approved. Contact support if you think that's a mistake.",
        ) from None
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    _set_cookie(response, await accounts.create_session(db, user.id))
    return await me_payload(db, user)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request, response: Response, db: DB) -> None:
    s = get_settings()
    if token := request.cookies.get(s.session_cookie_name):
        await accounts.delete_session(db, token)
    response.delete_cookie(s.session_cookie_name, path="/")


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=200)


@router.post("/me/password", status_code=status.HTTP_204_NO_CONTENT)
async def change_my_password(body: ChangePasswordIn, request: Request, user: CurrentUser, db: DB) -> None:
    """Change your own password. Other devices are signed out; this one stays signed in."""
    if not verify_password(user.password_hash, body.current_password):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your current password is incorrect")
    user.password_hash = hash_password(body.new_password)
    await accounts.end_sessions(db, user.id, keep_token=request.cookies.get(get_settings().session_cookie_name))
    await db.commit()


@router.get("/me")
async def me(user: CurrentUser, db: DB) -> dict[str, Any]:
    return await me_payload(db, user)
