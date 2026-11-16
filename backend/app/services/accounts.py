"""Sign-up, login and sessions."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import Organization, OrganizationMember, Session, User, Workspace, WorkspaceMember
from app.services.security import hash_password, hash_token, new_session_token, verify_password


class EmailTakenError(Exception):
    pass


class DeactivatedError(Exception):
    """Right password, but an admin has deactivated the account."""


class PendingApprovalError(Exception):
    """Right password, but a platform admin has not approved the account yet."""


class RejectedError(Exception):
    """Right password, but signup was rejected."""


def can_sign_in(user: User) -> None:
    """Raise if this user must not receive a session."""
    if not user.is_active:
        raise DeactivatedError
    if user.approval_status == "pending":
        raise PendingApprovalError
    if user.approval_status == "rejected":
        raise RejectedError


@dataclass
class SignUpResult:
    user: User
    organization: Organization
    workspace: Workspace


def normalize_email(email: str) -> str:
    return email.strip().lower()


async def sign_up(db: AsyncSession, *, name: str, email: str, password: str) -> SignUpResult:
    """Create a user, their organization (as owner) and a first workspace — atomically.

    Self-serve signups are `pending` until a platform admin approves (unless the email is in
    PLATFORM_ADMIN_EMAILS). No session is created here — the auth route decides that.
    """
    email = normalize_email(email)
    name = name.strip()
    if await db.scalar(select(User.id).where(User.email == email)):
        raise EmailTakenError
    settings = get_settings()
    # Tests keep immediate access; platform admins are never locked out of their own signup.
    approved = settings.app_env == "test" or email in settings.platform_admin_email_set()
    try:
        user = User(
            name=name,
            email=email,
            password_hash=hash_password(password),
            approval_status="approved" if approved else "pending",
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
    except IntegrityError as exc:  # concurrent sign-up with the same email
        await db.rollback()
        raise EmailTakenError from exc
    return SignUpResult(user=user, organization=org, workspace=workspace)


async def authenticate(db: AsyncSession, *, email: str, password: str) -> User | None:
    user = await db.scalar(select(User).where(User.email == normalize_email(email)))
    if user and verify_password(user.password_hash, password):
        can_sign_in(user)  # Deactivated / pending / rejected
        return user
    return None


async def create_session(db: AsyncSession, user_id: uuid.UUID) -> str:
    token = new_session_token()
    ttl = timedelta(days=get_settings().session_ttl_days)
    db.add(Session(token_hash=hash_token(token), user_id=user_id, expires_at=datetime.now(UTC) + ttl))
    await db.commit()
    return token


async def user_for_session(db: AsyncSession, token: str) -> User | None:
    row = await db.execute(
        select(User)
        .join(Session, Session.user_id == User.id)
        .where(
            Session.token_hash == hash_token(token),
            Session.expires_at > datetime.now(UTC),
            User.is_active,
            User.approval_status == "approved",
        )
    )
    return row.scalar_one_or_none()


async def end_sessions(db: AsyncSession, user_id: uuid.UUID, *, keep_token: str | None = None) -> None:
    """Sign a user out everywhere (after a password change or deactivation), optionally keeping one session."""
    query = delete(Session).where(Session.user_id == user_id)
    if keep_token:
        query = query.where(Session.token_hash != hash_token(keep_token))
    await db.execute(query)


async def delete_session(db: AsyncSession, token: str) -> None:
    await db.execute(delete(Session).where(Session.token_hash == hash_token(token)))
    await db.commit()
