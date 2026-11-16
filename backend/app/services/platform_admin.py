"""Platform (Roarr staff) admin helpers — not workspace org admins."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import (
    ConnectorCredential,
    Conversation,
    Organization,
    OrganizationMember,
    Run,
    Session,
    User,
    Workspace,
    WorkspaceMember,
)
from app.services.accounts import normalize_email


def is_platform_admin(user: User) -> bool:
    return normalize_email(user.email) in get_settings().platform_admin_email_set()


def user_card(u: User) -> dict[str, Any]:
    return {
        "id": str(u.id),
        "name": u.name,
        "email": u.email,
        "approval_status": u.approval_status,
        "is_active": u.is_active,
        "created_at": u.created_at.isoformat() if u.created_at else None,
        "managed_by": str(u.managed_by) if u.managed_by else None,
    }


def _cost(u: Any, key: str = "cost_usd") -> float:
    return float((u or {}).get(key) or 0)


async def list_pending(db: AsyncSession) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(User).where(User.approval_status == "pending").order_by(User.created_at.desc())
        )
    ).scalars().all()
    return [user_card(u) for u in rows]


async def list_users_with_usage(db: AsyncSession) -> list[dict[str, Any]]:
    """Active + approved users with usage / connector summary (who uses what)."""
    users = (
        await db.execute(
            select(User)
            .where(User.approval_status == "approved", User.is_active.is_(True))
            .order_by(User.created_at.desc())
        )
    ).scalars().all()
    if not users:
        return []

    ids = [u.id for u in users]
    since = datetime.now(UTC) - timedelta(days=30)

    runs_30d: dict[uuid.UUID, dict[str, float | int]] = {}
    raw_runs = (
        await db.execute(
            select(Run.created_by, Run.usage).where(Run.created_by.in_(ids), Run.created_at >= since)
        )
    ).all()
    for uid, usage in raw_runs:
        if uid is None:
            continue
        bucket = runs_30d.setdefault(uid, {"runs": 0, "cost_usd": 0.0})
        bucket["runs"] = int(bucket["runs"]) + 1
        bucket["cost_usd"] = float(bucket["cost_usd"]) + _cost(usage)

    chat_rows = (
        await db.execute(
            select(Conversation.created_by, func.count(Conversation.id))
            .where(Conversation.created_by.in_(ids))
            .group_by(Conversation.created_by)
        )
    ).all()
    chats = {uid: int(n) for uid, n in chat_rows}

    conn_rows = (
        await db.execute(
            select(ConnectorCredential.created_by, ConnectorCredential.provider, Workspace.name)
            .join(Workspace, Workspace.id == ConnectorCredential.workspace_id)
            .where(ConnectorCredential.created_by.in_(ids), ConnectorCredential.status == "connected")
        )
    ).all()
    connectors: dict[uuid.UUID, list[dict[str, str]]] = {}
    for uid, provider, ws_name in conn_rows:
        if uid is None:
            continue
        connectors.setdefault(uid, []).append({"provider": provider, "workspace": ws_name})

    # Also show connectors on workspaces they own/belong to (created_by may be null on old rows).
    member_ws = (
        await db.execute(
            select(WorkspaceMember.user_id, ConnectorCredential.provider, Workspace.name)
            .join(Workspace, Workspace.id == WorkspaceMember.workspace_id)
            .join(ConnectorCredential, ConnectorCredential.workspace_id == Workspace.id)
            .where(WorkspaceMember.user_id.in_(ids), ConnectorCredential.status == "connected")
        )
    ).all()
    for uid, provider, ws_name in member_ws:
        items = connectors.setdefault(uid, [])
        entry = {"provider": provider, "workspace": ws_name}
        if entry not in items:
            items.append(entry)

    org_rows = (
        await db.execute(
            select(OrganizationMember.user_id, Organization.name, OrganizationMember.role)
            .join(Organization, Organization.id == OrganizationMember.organization_id)
            .where(OrganizationMember.user_id.in_(ids))
            .order_by(Organization.created_at)
        )
    ).all()
    orgs: dict[uuid.UUID, list[dict[str, str]]] = {}
    for uid, name, role in org_rows:
        orgs.setdefault(uid, []).append({"name": name, "role": role})

    session_rows = (
        await db.execute(
            select(Session.user_id, func.max(Session.created_at), func.count(Session.id))
            .where(Session.user_id.in_(ids), Session.expires_at > datetime.now(UTC))
            .group_by(Session.user_id)
        )
    ).all()
    sessions = {
        uid: {"last_session_at": last.isoformat() if last else None, "active_sessions": int(n)}
        for uid, last, n in session_rows
    }

    out: list[dict[str, Any]] = []
    for u in users:
        usage = runs_30d.get(u.id, {"runs": 0, "cost_usd": 0.0})
        sess = sessions.get(u.id, {"last_session_at": None, "active_sessions": 0})
        out.append(
            {
                **user_card(u),
                "is_platform_admin": is_platform_admin(u),
                "organizations": orgs.get(u.id, []),
                "chats_total": chats.get(u.id, 0),
                "runs_30d": usage["runs"],
                "cost_usd_30d": round(usage["cost_usd"], 4),
                "connectors": connectors.get(u.id, []),
                "active_sessions": sess["active_sessions"],
                "last_session_at": sess["last_session_at"],
            }
        )
    return out


async def set_approval(db: AsyncSession, user_id: uuid.UUID, status: str) -> User:
    from app.services.accounts import end_sessions

    if status not in ("approved", "rejected", "pending"):
        raise ValueError("invalid status")
    user = await db.get(User, user_id)
    if user is None:
        raise LookupError("user not found")
    user.approval_status = status
    if status != "approved":
        await end_sessions(db, user.id)
    await db.commit()
    await db.refresh(user)
    return user
