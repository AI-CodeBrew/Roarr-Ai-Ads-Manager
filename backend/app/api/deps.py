import uuid
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import User, Workspace, WorkspaceMember
from app.db.session import get_db
from app.services.accounts import user_for_session
from app.services.permissions import allows

DB = Annotated[AsyncSession, Depends(get_db)]


async def current_user(request: Request, db: DB) -> User:
    token = request.cookies.get(get_settings().session_cookie_name)
    user = await user_for_session(db, token) if token else None
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


async def require_workspace_member(db: AsyncSession, workspace_id: uuid.UUID, user: User) -> Workspace:
    ws = await db.scalar(
        select(Workspace)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(Workspace.id == workspace_id, WorkspaceMember.user_id == user.id)
    )
    if ws is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Workspace not found")
    return ws


async def current_workspace(workspace_id: uuid.UUID, user: CurrentUser, db: DB) -> Workspace:
    return await require_workspace_member(db, workspace_id, user)


CurrentWorkspace = Annotated[Workspace, Depends(current_workspace)]


NO_ACCESS = "You don't have access to this. Ask a workspace admin to change your access."


async def require_access(db: AsyncSession, workspace_id: uuid.UUID, user: User, area: str, level: str) -> Workspace:
    """The workspace, if the user is a member whose access covers `level` in `area` (services/permissions.py)."""
    row = (
        await db.execute(
            select(Workspace, WorkspaceMember)
            .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
            .where(Workspace.id == workspace_id, WorkspaceMember.user_id == user.id)
        )
    ).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Workspace not found")
    ws, member = row
    if not allows(member.role, member.permissions, area, level):
        raise HTTPException(status.HTTP_403_FORBIDDEN, NO_ACCESS)
    return ws


def _needs(area: str, level: str) -> Any:
    async def dependency(workspace_id: uuid.UUID, user: CurrentUser, db: DB) -> Workspace:
        return await require_access(db, workspace_id, user, area, level)

    return Depends(dependency)


ChatRead = Annotated[Workspace, _needs("chat", "read")]
ChatWrite = Annotated[Workspace, _needs("chat", "write")]
IntegrationsRead = Annotated[Workspace, _needs("integrations", "read")]
IntegrationsWrite = Annotated[Workspace, _needs("integrations", "write")]
KnowledgeRead = Annotated[Workspace, _needs("knowledge", "read")]
KnowledgeWrite = Annotated[Workspace, _needs("knowledge", "write")]
UsageRead = Annotated[Workspace, _needs("usage", "read")]
