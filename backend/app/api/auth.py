from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, Field, model_validator
from sqlalchemy import select

from app.api.deps import DB, CurrentUser
from app.config import get_settings
from app.db.models import Organization, OrganizationMember, User, Workspace, WorkspaceMember
from app.services import accounts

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
            select(Workspace, WorkspaceMember.role)
            .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
            .where(WorkspaceMember.user_id == user.id)
            .order_by(Workspace.created_at)
        )
    ).all()
    return {
        "user": {"id": str(user.id), "name": user.name, "email": user.email},
        "organizations": [{"id": str(o.id), "name": o.name, "role": r} for o, r in orgs],
        "workspaces": [
            {"id": str(w.id), "name": w.name, "organization_id": str(w.organization_id), "role": r}
            for w, r in workspaces
        ],
    }


@router.post("/auth/signup", status_code=status.HTTP_201_CREATED)
async def signup(body: SignUpIn, response: Response, db: DB) -> dict[str, Any]:
    try:
        result = await accounts.sign_up(db, name=body.name, email=body.email, password=body.password)
    except accounts.EmailTakenError:
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists") from None
    _set_cookie(response, await accounts.create_session(db, result.user.id))
    return await me_payload(db, result.user)


@router.post("/auth/login")
async def login(body: LoginIn, response: Response, db: DB) -> dict[str, Any]:
    user = await accounts.authenticate(db, email=body.email, password=body.password)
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


@router.get("/me")
async def me(user: CurrentUser, db: DB) -> dict[str, Any]:
    return await me_payload(db, user)
