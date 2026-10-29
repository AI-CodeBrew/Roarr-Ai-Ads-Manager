"""Organizations, workspaces, members, and the workspace's memory files (settings screens).

Roles: organization owner/admin can rename the organization and add workspaces; workspace
owner/admin can rename the workspace. Any workspace member can see its members and read or edit
its memory (the agent's notes and the store profile).
"""

import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select

from app.api.deps import DB, CurrentUser, CurrentWorkspace
from app.db.models import Organization, OrganizationMember, User, Workspace, WorkspaceMember
from app.runtime import get_runtime

router = APIRouter(tags=["workspaces"])

MANAGERS = ("owner", "admin")
# Memory files the settings screen shows: (name in the API, key in the LangGraph store, label).
MEMORY_FILES = {
    "agents": ("/AGENTS.md", "Agent notes"),
    "store-profile": ("/store-profile.md", "Store profile"),
}
MAX_MEMORY_CHARS = 50_000


class NameIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("Name is required")
        return v


class MemoryIn(BaseModel):
    content: str = Field(max_length=MAX_MEMORY_CHARS)


async def _org_role(db: DB, org_id: uuid.UUID, user: User) -> tuple[Organization, str]:
    row = (
        await db.execute(
            select(Organization, OrganizationMember.role)
            .join(OrganizationMember, OrganizationMember.organization_id == Organization.id)
            .where(Organization.id == org_id, OrganizationMember.user_id == user.id)
        )
    ).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found")
    return row[0], row[1]


def _ws(w: Workspace, role: str | None = None, members: int | None = None) -> dict[str, Any]:
    return {
        "id": str(w.id),
        "name": w.name,
        "organization_id": str(w.organization_id),
        "created_at": w.created_at.isoformat() if w.created_at else None,
        **({"role": role} if role else {}),
        **({"member_count": members} if members is not None else {}),
    }


@router.patch("/me")
async def update_me(body: NameIn, user: CurrentUser, db: DB) -> dict[str, Any]:
    from app.api.auth import me_payload

    user.name = body.name[:120]
    await db.commit()
    return await me_payload(db, user)


@router.get("/organizations/{org_id}")
async def get_organization(org_id: uuid.UUID, user: CurrentUser, db: DB) -> dict[str, Any]:
    org, role = await _org_role(db, org_id, user)
    my_roles = dict(
        (
            await db.execute(
                select(WorkspaceMember.workspace_id, WorkspaceMember.role).where(WorkspaceMember.user_id == user.id)
            )
        ).all()
    )
    counts = (
        await db.execute(
            select(Workspace, func.count(WorkspaceMember.user_id))
            .outerjoin(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
            .where(Workspace.organization_id == org.id)
            .group_by(Workspace.id)
            .order_by(Workspace.created_at)
        )
    ).all()
    # Owners and admins see every workspace in the organization; others only the ones they're in.
    workspaces = [_ws(w, my_roles.get(w.id), n) for w, n in counts if role in MANAGERS or w.id in my_roles]
    return {
        "id": str(org.id),
        "name": org.name,
        "role": role,
        "created_at": org.created_at.isoformat() if org.created_at else None,
        "workspaces": workspaces,
    }


@router.patch("/organizations/{org_id}")
async def rename_organization(org_id: uuid.UUID, body: NameIn, user: CurrentUser, db: DB) -> dict[str, Any]:
    org, role = await _org_role(db, org_id, user)
    if role not in MANAGERS:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only owners and admins can rename the organization")
    org.name = body.name
    await db.commit()
    return {"id": str(org.id), "name": org.name}


@router.post("/organizations/{org_id}/workspaces", status_code=status.HTTP_201_CREATED)
async def create_workspace(org_id: uuid.UUID, body: NameIn, user: CurrentUser, db: DB) -> dict[str, Any]:
    org, role = await _org_role(db, org_id, user)
    if role not in MANAGERS:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only owners and admins can add workspaces")
    ws = Workspace(organization_id=org.id, name=body.name)
    db.add(ws)
    await db.flush()
    db.add(WorkspaceMember(workspace_id=ws.id, user_id=user.id, role="owner"))
    await db.commit()
    await db.refresh(ws)
    return _ws(ws, "owner", 1)


async def _ws_role(db: DB, ws: Workspace, user: User) -> str:
    return (
        await db.scalar(
            select(WorkspaceMember.role).where(
                WorkspaceMember.workspace_id == ws.id, WorkspaceMember.user_id == user.id
            )
        )
        or "member"
    )


@router.patch("/workspaces/{workspace_id}")
async def rename_workspace(body: NameIn, ws: CurrentWorkspace, user: CurrentUser, db: DB) -> dict[str, Any]:
    if await _ws_role(db, ws, user) not in MANAGERS:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only owners and admins can rename the workspace")
    ws.name = body.name
    await db.commit()
    return _ws(ws)


@router.get("/workspaces/{workspace_id}/members")
async def list_members(ws: CurrentWorkspace, db: DB) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(User, WorkspaceMember.role, WorkspaceMember.created_at)
            .join(WorkspaceMember, WorkspaceMember.user_id == User.id)
            .where(WorkspaceMember.workspace_id == ws.id)
            .order_by(WorkspaceMember.created_at)
        )
    ).all()
    return [
        {"id": str(u.id), "name": u.name, "email": u.email, "role": role, "joined_at": joined.isoformat()}
        for u, role, joined in rows
    ]


def _namespace(ws: Workspace) -> tuple[str, ...]:
    # Same namespace the agent's /memories/ route uses (agent/factory.py).
    return ("workspaces", str(ws.id), "memories")


def _content(value: dict[str, Any]) -> str:
    raw = value.get("content")
    return "\n".join(raw) if isinstance(raw, list) else str(raw or "")


@router.get("/workspaces/{workspace_id}/memory")
async def get_memory(ws: CurrentWorkspace) -> list[dict[str, Any]]:
    store = get_runtime().store
    out = []
    for name, (key, label) in MEMORY_FILES.items():
        item = await store.aget(_namespace(ws), key)
        value = item.value if item else {}
        out.append(
            {
                "name": name,
                "label": label,
                "path": f"/memories{key}",
                "exists": item is not None,
                "content": _content(value) if item else "",
                "modified_at": value.get("modified_at"),
            }
        )
    return out


@router.put("/workspaces/{workspace_id}/memory/{name}")
async def put_memory(name: Literal["agents", "store-profile"], body: MemoryIn, ws: CurrentWorkspace) -> dict[str, Any]:
    store = get_runtime().store
    key, label = MEMORY_FILES[name]
    existing = await store.aget(_namespace(ws), key)
    now = datetime.now(UTC).isoformat()
    if not body.content.strip():
        if existing is not None:
            await store.adelete(_namespace(ws), key)
        return {
            "name": name,
            "label": label,
            "path": f"/memories{key}",
            "exists": False,
            "content": "",
            "modified_at": None,
        }
    created = (existing.value.get("created_at") if existing else None) or now
    await store.aput(
        _namespace(ws), key, {"content": body.content, "encoding": "utf-8", "created_at": created, "modified_at": now}
    )
    return {
        "name": name,
        "label": label,
        "path": f"/memories{key}",
        "exists": True,
        "content": body.content,
        "modified_at": now,
    }
