import uuid
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import User, Workspace, WorkspaceMember
from app.db.session import get_db
from app.services.accounts import user_for_session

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
