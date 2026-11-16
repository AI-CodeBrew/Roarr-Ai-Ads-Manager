"""The workspace's team: who is in it and what each person may do.

Owners and admins add teammates by creating an account for them (a name, an email and a first
password), so nobody has to share the main login. They choose the person's access (a role, or
custom access per area: services/permissions.py), and can later change it, reset the password,
deactivate or reactivate the account, or remove the person.

Rules:
- Only owners and admins manage the team. Nobody changes their own access here.
- The owner can't be changed or removed. Only the owner can make someone an admin or manage one.
- Password resets, renaming, deactivating and deleting apply only to accounts this organization
  created (`users.managed_by`). Someone who signed up themselves keeps control of their own account;
  they can still be given different access or removed from the workspace.
"""

import uuid
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import DB, CurrentUser, CurrentWorkspace
from app.db.models import OrganizationMember, User, Workspace, WorkspaceMember
from app.services import accounts
from app.services.permissions import MANAGERS, clean_overrides, effective
from app.services.security import hash_password

router = APIRouter(tags=["members"])

Role = Literal["admin", "member", "viewer"]
Password = Field(min_length=8, max_length=200)


def _name(v: str) -> str:
    v = " ".join(v.split())
    if not v:
        raise ValueError("Name is required")
    return v


class AccessIn(BaseModel):
    @field_validator("permissions", check_fields=False)
    @classmethod
    def _permissions(cls, v: dict[str, str] | None) -> dict[str, str] | None:
        return clean_overrides(v)


class AddMemberIn(AccessIn):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Password
    role: Role = "member"
    permissions: dict[str, str] | None = None  # custom access; omit for the role's preset

    _clean_name = field_validator("name")(_name)


class UpdateMemberIn(AccessIn):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    role: Role | None = None
    permissions: dict[str, str] | None = None  # sent with `role`: the custom access, or null for the preset
    active: bool | None = None

    _clean_name = field_validator("name")(lambda v: _name(v) if v is not None else v)


class PasswordIn(BaseModel):
    password: str = Password


def _member(user: User, m: WorkspaceMember, ws: Workspace, *, me: User, my_role: str) -> dict[str, Any]:
    managed = user.managed_by == ws.organization_id
    # What the person asking may do with this member (the UI shows only these actions).
    can_manage = (
        my_role in MANAGERS and user.id != me.id and m.role != "owner" and (m.role != "admin" or my_role == "owner")
    )
    return {
        "id": str(user.id),
        "name": user.name,
        "email": user.email,
        "role": m.role,
        "custom": bool(m.permissions) and m.role not in MANAGERS,
        "permissions": effective(m.role, m.permissions),
        "active": user.is_active,
        "managed": managed,
        "can_manage": can_manage,
        "can_manage_account": can_manage and managed,
        "joined_at": m.created_at.isoformat(),
    }


async def _my_role(db: DB, ws: Workspace, user: User) -> str:
    role = await db.scalar(
        select(WorkspaceMember.role).where(WorkspaceMember.workspace_id == ws.id, WorkspaceMember.user_id == user.id)
    )
    return role or "viewer"


async def _manager_role(db: DB, ws: Workspace, user: User) -> str:
    role = await _my_role(db, ws, user)
    if role not in MANAGERS:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only owners and admins can manage the team")
    return role


async def _target(db: DB, ws: Workspace, user_id: uuid.UUID, me: User, my_role: str) -> tuple[User, WorkspaceMember]:
    """The member being managed, after checking the person asking is allowed to manage them."""
    row = (
        await db.execute(
            select(User, WorkspaceMember)
            .join(WorkspaceMember, WorkspaceMember.user_id == User.id)
            .where(WorkspaceMember.workspace_id == ws.id, User.id == user_id)
        )
    ).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member not found")
    target, membership = row
    if target.id == me.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You can't change your own access here")
    if membership.role == "owner":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "The owner can't be changed")
    if membership.role == "admin" and my_role != "owner":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the owner can manage an admin")
    return target, membership


def _account_only(target: User, ws: Workspace) -> None:
    if target.managed_by != ws.organization_id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "This person signed up with their own account, so only they can change it. "
            "You can still change their access or remove them.",
        )


def _may_grant(role: str | None, my_role: str) -> None:
    if role == "admin" and my_role != "owner":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the owner can make someone an admin")


@router.get("/workspaces/{workspace_id}/members")
async def list_members(ws: CurrentWorkspace, user: CurrentUser, db: DB) -> list[dict[str, Any]]:
    my_role = await _my_role(db, ws, user)
    rows = (
        await db.execute(
            select(User, WorkspaceMember)
            .join(WorkspaceMember, WorkspaceMember.user_id == User.id)
            .where(WorkspaceMember.workspace_id == ws.id)
            .order_by(WorkspaceMember.created_at)
        )
    ).all()
    return [_member(u, m, ws, me=user, my_role=my_role) for u, m in rows]


@router.post("/workspaces/{workspace_id}/members", status_code=status.HTTP_201_CREATED)
async def add_member(body: AddMemberIn, ws: CurrentWorkspace, user: CurrentUser, db: DB) -> dict[str, Any]:
    """Create a teammate's account and add them to this workspace."""
    my_role = await _manager_role(db, ws, user)
    _may_grant(body.role, my_role)
    overrides = None if body.role == "admin" else body.permissions
    email = accounts.normalize_email(body.email)

    existing = await db.scalar(select(User).where(User.email == email))
    if existing is not None:
        already = await db.scalar(
            select(WorkspaceMember.user_id).where(
                WorkspaceMember.workspace_id == ws.id, WorkspaceMember.user_id == existing.id
            )
        )
        if already:
            raise HTTPException(status.HTTP_409_CONFLICT, "This person is already in this workspace")
        if existing.managed_by != ws.organization_id:
            raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
        # A teammate this organization already created, joining another of its workspaces:
        # they keep their existing password.
        target = existing
    else:
        target = User(
            name=body.name,
            email=email,
            password_hash=hash_password(body.password),
            managed_by=ws.organization_id,
            approval_status="approved",  # teammates skip the public signup queue
        )
        db.add(target)
        try:
            await db.flush()
        except IntegrityError:  # the same email added twice at once
            await db.rollback()
            raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists") from None
        db.add(OrganizationMember(organization_id=ws.organization_id, user_id=target.id, role="member"))

    membership = WorkspaceMember(workspace_id=ws.id, user_id=target.id, role=body.role, permissions=overrides)
    db.add(membership)
    await db.commit()
    await db.refresh(membership)
    return {**_member(target, membership, ws, me=user, my_role=my_role), "existing_account": existing is not None}


@router.patch("/workspaces/{workspace_id}/members/{user_id}")
async def update_member(
    user_id: uuid.UUID, body: UpdateMemberIn, ws: CurrentWorkspace, user: CurrentUser, db: DB
) -> dict[str, Any]:
    """Change a member's access, name, or whether their account is active."""
    my_role = await _manager_role(db, ws, user)
    target, membership = await _target(db, ws, user_id, user, my_role)

    if body.role is not None:
        _may_grant(body.role, my_role)
        membership.role = body.role
        membership.permissions = None if body.role == "admin" else body.permissions
    if body.name is not None and body.name != target.name:
        _account_only(target, ws)
        target.name = body.name
    if body.active is not None and body.active != target.is_active:
        _account_only(target, ws)
        target.is_active = body.active
        if not body.active:
            await accounts.end_sessions(db, target.id)
    await db.commit()
    await db.refresh(membership)
    return _member(target, membership, ws, me=user, my_role=my_role)


@router.post("/workspaces/{workspace_id}/members/{user_id}/password", status_code=status.HTTP_204_NO_CONTENT)
async def reset_member_password(
    user_id: uuid.UUID, body: PasswordIn, ws: CurrentWorkspace, user: CurrentUser, db: DB
) -> None:
    """Set a new password for a teammate's account. They're signed out everywhere."""
    my_role = await _manager_role(db, ws, user)
    target, _ = await _target(db, ws, user_id, user, my_role)
    _account_only(target, ws)
    target.password_hash = hash_password(body.password)
    await accounts.end_sessions(db, target.id)
    await db.commit()


@router.delete("/workspaces/{workspace_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(user_id: uuid.UUID, ws: CurrentWorkspace, user: CurrentUser, db: DB) -> None:
    """Remove someone from this workspace. An account this organization created is deleted with its
    last workspace; chats they started stay in the workspace."""
    my_role = await _manager_role(db, ws, user)
    target, membership = await _target(db, ws, user_id, user, my_role)
    await db.delete(membership)
    await db.flush()
    remaining = await db.scalar(
        select(func.count())
        .select_from(WorkspaceMember)
        .join(Workspace, Workspace.id == WorkspaceMember.workspace_id)
        .where(WorkspaceMember.user_id == target.id, Workspace.organization_id == ws.organization_id)
    )
    if not remaining:
        if target.managed_by == ws.organization_id:
            await db.delete(target)  # sessions and memberships go with it
        else:
            org_member = await db.get(OrganizationMember, (ws.organization_id, target.id))
            if org_member is not None and org_member.role != "owner":
                await db.delete(org_member)
    await db.commit()
