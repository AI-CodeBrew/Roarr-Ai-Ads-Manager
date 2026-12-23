"""Platform (Roarr staff) admin helpers — not workspace org admins."""

from __future__ import annotations

import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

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
from app.services import credits as credits_svc
from app.services.accounts import EmailTakenError, end_sessions, normalize_email
from app.services.security import hash_password


def user_card(u: User, *, used_usd: float = 0.0) -> dict[str, Any]:
    snap = credits_svc.credits_snapshot(granted=u.credits_granted, used_usd=used_usd)
    return {
        "id": str(u.id),
        "name": u.name,
        "email": u.email,
        "approval_status": u.approval_status,
        "is_active": u.is_active,
        "created_at": u.created_at.isoformat() if u.created_at else None,
        "managed_by": str(u.managed_by) if u.managed_by else None,
        **snap,
    }


async def _user_cost_totals(db: AsyncSession, user_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, float]]:
    """All-time and 30d cost (USD) per user from runs they created."""
    if not user_ids:
        return {}
    since = datetime.now(UTC) - timedelta(days=30)
    totals: dict[uuid.UUID, dict[str, float]] = {
        uid: {"cost_usd_total": 0.0, "cost_usd_30d": 0.0, "runs_total": 0, "runs_30d": 0} for uid in user_ids
    }
    for uid, n, cost in (
        await db.execute(
            select(
                Run.created_by,
                func.count(Run.id),
                func.coalesce(func.sum(Run.usage["cost_usd"].as_float()), 0.0),
            )
            .where(Run.created_by.in_(user_ids))
            .group_by(Run.created_by)
        )
    ).all():
        if uid is None:
            continue
        totals[uid]["runs_total"] = int(n)
        totals[uid]["cost_usd_total"] = float(cost or 0)
    for uid, n, cost in (
        await db.execute(
            select(
                Run.created_by,
                func.count(Run.id),
                func.coalesce(func.sum(Run.usage["cost_usd"].as_float()), 0.0),
            )
            .where(Run.created_by.in_(user_ids), Run.created_at >= since)
            .group_by(Run.created_by)
        )
    ).all():
        if uid is None:
            continue
        totals[uid]["runs_30d"] = int(n)
        totals[uid]["cost_usd_30d"] = float(cost or 0)
    return totals


def _cost(u: Any, key: str = "cost_usd") -> float:
    return float((u or {}).get(key) or 0)


async def dashboard_stats(db: AsyncSession) -> dict[str, Any]:
    """Fast counts for the admin home — grouped SQL, no per-row usage walk."""
    since = datetime.now(UTC) - timedelta(days=30)
    # One query for all user status buckets
    buckets = (
        await db.execute(
            select(User.approval_status, User.is_active, func.count()).group_by(User.approval_status, User.is_active)
        )
    ).all()
    pending = active = suspended = rejected = total = 0
    for status, is_active, n in buckets:
        n = int(n)
        total += n
        if status == "pending":
            pending += n
        elif status == "rejected":
            rejected += n
        elif status == "approved":
            if is_active:
                active += n
            else:
                suspended += n

    runs_30d = int(await db.scalar(select(func.count()).select_from(Run).where(Run.created_at >= since)) or 0)
    # Single SQL sum over JSON — avoid pulling every usage blob into Python
    cost_raw = await db.scalar(
        select(func.coalesce(func.sum(Run.usage["cost_usd"].as_float()), 0.0)).where(Run.created_at >= since)
    )
    cost_total_raw = await db.scalar(select(func.coalesce(func.sum(Run.usage["cost_usd"].as_float()), 0.0)))
    try:
        cost_usd_30d = round(float(cost_raw or 0), 4)
    except (TypeError, ValueError):
        cost_usd_30d = 0.0
    try:
        cost_usd_total = round(float(cost_total_raw or 0), 4)
    except (TypeError, ValueError):
        cost_usd_total = 0.0

    recent_pending = (
        (
            await db.execute(
                select(User).where(User.approval_status == "pending").order_by(User.created_at.desc()).limit(5)
            )
        )
        .scalars()
        .all()
    )
    return {
        "counts": {
            "pending": pending,
            "active": active,
            "suspended": suspended,
            "rejected": rejected,
            "total": total,
            "runs_30d": runs_30d,
            "cost_usd_30d": cost_usd_30d,
            "cost_usd_total": cost_usd_total,
        },
        "recent_pending": [user_card(u) for u in recent_pending],
    }


async def list_pending(db: AsyncSession) -> list[dict[str, Any]]:
    rows = (
        (await db.execute(select(User).where(User.approval_status == "pending").order_by(User.created_at.desc())))
        .scalars()
        .all()
    )
    return [user_card(u) for u in rows]


async def list_users(db: AsyncSession, *, status: str | None = None) -> list[dict[str, Any]]:
    """Merchant users with light aggregates (SQL group-by, no per-run Python walk)."""
    q = select(User).order_by(User.created_at.desc())
    if status == "active":
        q = q.where(User.approval_status == "approved", User.is_active.is_(True))
    elif status == "suspended":
        q = q.where(User.approval_status == "approved", User.is_active.is_(False))
    elif status == "pending":
        q = q.where(User.approval_status == "pending")
    elif status == "rejected":
        q = q.where(User.approval_status == "rejected")
    elif status == "approved":
        q = q.where(User.approval_status == "approved")
    users = (await db.execute(q)).scalars().all()
    if not users:
        return []

    ids = [u.id for u in users]
    costs = await _user_cost_totals(db, ids)

    chats = {
        uid: int(n)
        for uid, n in (
            await db.execute(
                select(Conversation.created_by, func.count(Conversation.id))
                .where(Conversation.created_by.in_(ids))
                .group_by(Conversation.created_by)
            )
        ).all()
    }

    connectors: dict[uuid.UUID, list[str]] = {}
    for uid, provider in (
        await db.execute(
            select(WorkspaceMember.user_id, ConnectorCredential.provider)
            .join(Workspace, Workspace.id == WorkspaceMember.workspace_id)
            .join(ConnectorCredential, ConnectorCredential.workspace_id == Workspace.id)
            .where(WorkspaceMember.user_id.in_(ids), ConnectorCredential.status == "connected")
            .distinct()
        )
    ).all():
        items = connectors.setdefault(uid, [])
        if provider not in items:
            items.append(provider)

    orgs: dict[uuid.UUID, list[dict[str, str]]] = {}
    for uid, name, role in (
        await db.execute(
            select(OrganizationMember.user_id, Organization.name, OrganizationMember.role)
            .join(Organization, Organization.id == OrganizationMember.organization_id)
            .where(OrganizationMember.user_id.in_(ids))
        )
    ).all():
        orgs.setdefault(uid, []).append({"name": name, "role": role})

    sessions = {
        uid: {"last_session_at": last.isoformat() if last else None, "active_sessions": int(n)}
        for uid, last, n in (
            await db.execute(
                select(Session.user_id, func.max(Session.created_at), func.count(Session.id))
                .where(Session.user_id.in_(ids), Session.expires_at > datetime.now(UTC))
                .group_by(Session.user_id)
            )
        ).all()
    }

    out: list[dict[str, Any]] = []
    for u in users:
        usage = costs.get(u.id, {"runs": 0, "runs_30d": 0, "cost_usd_total": 0.0, "cost_usd_30d": 0.0})
        sess = sessions.get(u.id, {"last_session_at": None, "active_sessions": 0})
        out.append(
            {
                **user_card(u, used_usd=float(usage["cost_usd_total"])),
                "organizations": orgs.get(u.id, []),
                "chats_total": chats.get(u.id, 0),
                "runs_30d": int(usage["runs_30d"]),
                "runs_total": int(usage["runs_total"]),
                "cost_usd_30d": round(float(usage["cost_usd_30d"]), 4),
                "cost_usd_total": round(float(usage["cost_usd_total"]), 4),
                "connectors": connectors.get(u.id, []),
                "active_sessions": sess["active_sessions"],
                "last_session_at": sess["last_session_at"],
            }
        )
    return out


async def get_user(db: AsyncSession, user_id: uuid.UUID) -> dict[str, Any]:
    user = await db.get(User, user_id)
    if user is None:
        raise LookupError("user not found")
    costs = await _user_cost_totals(db, [user_id])
    usage = costs.get(user_id, {"runs_total": 0, "runs_30d": 0, "cost_usd_total": 0.0, "cost_usd_30d": 0.0})

    org_rows = (
        await db.execute(
            select(Organization.name, OrganizationMember.role)
            .join(Organization, Organization.id == OrganizationMember.organization_id)
            .where(OrganizationMember.user_id == user_id)
        )
    ).all()
    connector_rows = (
        (
            await db.execute(
                select(ConnectorCredential.provider)
                .join(Workspace, Workspace.id == ConnectorCredential.workspace_id)
                .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
                .where(WorkspaceMember.user_id == user_id, ConnectorCredential.status == "connected")
                .distinct()
            )
        )
        .scalars()
        .all()
    )
    chats_total = int(
        await db.scalar(select(func.count(Conversation.id)).where(Conversation.created_by == user_id)) or 0
    )
    sess = (
        await db.execute(
            select(func.max(Session.created_at), func.count(Session.id)).where(
                Session.user_id == user_id, Session.expires_at > datetime.now(UTC)
            )
        )
    ).one()
    last_session_at, active_sessions = sess[0], int(sess[1] or 0)

    return {
        **user_card(user, used_usd=float(usage["cost_usd_total"])),
        "organizations": [{"name": name, "role": role} for name, role in org_rows],
        "chats_total": chats_total,
        "runs_30d": int(usage["runs_30d"]),
        "runs_total": int(usage["runs_total"]),
        "cost_usd_30d": round(float(usage["cost_usd_30d"]), 4),
        "cost_usd_total": round(float(usage["cost_usd_total"]), 4),
        "connectors": list(connector_rows),
        "active_sessions": active_sessions,
        "last_session_at": last_session_at.isoformat() if last_session_at else None,
    }


async def update_user(
    db: AsyncSession,
    user_id: uuid.UUID,
    *,
    name: str | None = None,
    email: str | None = None,
    is_active: bool | None = None,
    approval_status: str | None = None,
    credits_granted: int | None = None,
) -> User:
    user = await db.get(User, user_id)
    if user is None:
        raise LookupError("user not found")
    if name is not None:
        name = name.strip()
        if not name:
            raise ValueError("name required")
        user.name = name
    if email is not None:
        email = normalize_email(email)
        other = await db.scalar(select(User.id).where(User.email == email, User.id != user_id))
        if other:
            raise EmailTakenError
        if email != user.email:
            user.email = email
            await end_sessions(db, user.id)
    if is_active is not None:
        user.is_active = is_active
        if not is_active:
            await end_sessions(db, user.id)
    if approval_status is not None:
        if approval_status not in ("approved", "rejected", "pending"):
            raise ValueError("invalid status")
        user.approval_status = approval_status
        if approval_status == "approved":
            user.is_active = True
            if user.credits_granted <= 0:
                user.credits_granted = credits_svc.DEFAULT_SIGNUP_CREDITS
        else:
            await end_sessions(db, user.id)
    if credits_granted is not None:
        if credits_granted < 0:
            raise ValueError("credits cannot be negative")
        user.credits_granted = int(credits_granted)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise EmailTakenError from exc
    await db.refresh(user)
    return user


async def grant_credits(db: AsyncSession, user_id: uuid.UUID, amount: int) -> User:
    """Add credits to the user's allotment (amount may be negative to claw back)."""
    if amount == 0:
        raise ValueError("amount required")
    user = await db.get(User, user_id)
    if user is None:
        raise LookupError("user not found")
    new_total = int(user.credits_granted or 0) + int(amount)
    if new_total < 0:
        raise ValueError("credits cannot go below zero")
    user.credits_granted = new_total
    await db.commit()
    await db.refresh(user)
    return user


async def set_approval(db: AsyncSession, user_id: uuid.UUID, status: str) -> User:
    if status not in ("approved", "rejected", "pending"):
        raise ValueError("invalid status")
    user = await db.get(User, user_id)
    if user is None:
        raise LookupError("user not found")
    user.approval_status = status
    if status == "approved":
        user.is_active = True
        if int(user.credits_granted or 0) <= 0:
            user.credits_granted = credits_svc.DEFAULT_SIGNUP_CREDITS
    else:
        await end_sessions(db, user.id)
    await db.commit()
    await db.refresh(user)
    return user


async def set_active(db: AsyncSession, user_id: uuid.UUID, active: bool) -> User:
    user = await db.get(User, user_id)
    if user is None:
        raise LookupError("user not found")
    user.is_active = active
    if not active:
        await end_sessions(db, user.id)
    await db.commit()
    await db.refresh(user)
    return user


async def create_user(
    db: AsyncSession,
    *,
    name: str,
    email: str,
    password: str | None = None,
    credits_granted: int | None = None,
) -> tuple[User, str]:
    """Create an approved merchant account (+ org + workspace). Returns user and plaintext password."""
    email = normalize_email(email)
    name = name.strip()
    if not name:
        raise ValueError("name required")
    if await db.scalar(select(User.id).where(User.email == email)):
        raise EmailTakenError
    plain = password.strip() if password else secrets.token_urlsafe(12)
    if len(plain) < 8:
        raise ValueError("password must be at least 8 characters")
    allotment = credits_svc.DEFAULT_SIGNUP_CREDITS if credits_granted is None else int(credits_granted)
    if allotment < 0:
        raise ValueError("credits cannot be negative")
    try:
        user = User(
            name=name,
            email=email,
            password_hash=hash_password(plain),
            approval_status="approved",
            is_active=True,
            credits_granted=allotment,
        )
        db.add(user)
        await db.flush()
        first_name = name.split()[0] if name else "My"
        org = Organization(name=f"{first_name}'s organization", created_by=user.id)
        db.add(org)
        await db.flush()
        db.add(OrganizationMember(organization_id=org.id, user_id=user.id, role="owner"))
        workspace = Workspace(organization_id=org.id, name="My workspace")
        db.add(workspace)
        await db.flush()
        db.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role="owner"))
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise EmailTakenError from exc
    await db.refresh(user)
    return user, plain


async def reset_password(db: AsyncSession, user_id: uuid.UUID, password: str | None = None) -> tuple[User, str]:
    user = await db.get(User, user_id)
    if user is None:
        raise LookupError("user not found")
    plain = password.strip() if password else secrets.token_urlsafe(12)
    if len(plain) < 8:
        raise ValueError("password must be at least 8 characters")
    user.password_hash = hash_password(plain)
    await end_sessions(db, user.id)
    await db.commit()
    await db.refresh(user)
    return user, plain
