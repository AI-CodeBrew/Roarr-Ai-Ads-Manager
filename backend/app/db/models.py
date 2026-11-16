"""Database models.

Identity:   users → organization_members → organizations → workspaces → workspace_members
Auth:       sessions (opaque cookie token, stored hashed)
Connectors: connector_credentials (one row per workspace × provider)
Chat:       conversations → messages, runs → approvals
Assets:     assets → files (one file per version; bytes in local storage or S3)

Agent state itself (messages the model sees, todos, files) lives in the LangGraph
checkpointer tables, keyed by thread_id = conversation id. `messages` here is the
display transcript the UI renders.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


def _fk(target: str, *, nullable: bool = False, ondelete: str = "CASCADE") -> Mapped[Any]:
    return mapped_column(UUID(as_uuid=True), ForeignKey(target, ondelete=ondelete), nullable=nullable, index=True)


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = _pk()
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(320), unique=True)  # stored lower-cased
    password_hash: Mapped[str] = mapped_column(String(255))
    # False = deactivated by an admin: can't sign in, sessions are ended.
    is_active: Mapped[bool] = mapped_column(Boolean, server_default="true", default=True)
    # Self-serve signup starts as pending until a platform admin approves.
    # Teammates created by an org admin, and accounts that existed before this column, are approved.
    # pending | approved | rejected
    approval_status: Mapped[str] = mapped_column(String(20), server_default="approved", default="approved", index=True)
    # Set when an organization's admin created this account for a teammate. That organization's
    # admins may reset its password, deactivate it and delete it; accounts people signed up for
    # themselves (NULL) are never managed by anyone else.
    managed_by: Mapped[uuid.UUID | None] = _fk("organizations.id", nullable=True, ondelete="SET NULL")
    # Credits allotted by platform admin. Used credits = sum(run cost_usd) × CREDITS_PER_USD.
    credits_granted: Mapped[int] = mapped_column(Integer, server_default="0", default=0)
    created_at: Mapped[datetime] = _created()


class Organization(Base):
    __tablename__ = "organizations"
    id: Mapped[uuid.UUID] = _pk()
    name: Mapped[str] = mapped_column(String(200))
    created_by: Mapped[uuid.UUID | None] = _fk("users.id", nullable=True, ondelete="SET NULL")
    created_at: Mapped[datetime] = _created()


class OrganizationMember(Base):
    __tablename__ = "organization_members"
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    role: Mapped[str] = mapped_column(String(20), default="member")  # owner | admin | member
    created_at: Mapped[datetime] = _created()


class Workspace(Base):
    __tablename__ = "workspaces"
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _fk("organizations.id")
    name: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = _created()


class WorkspaceMember(Base):
    __tablename__ = "workspace_members"
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    role: Mapped[str] = mapped_column(String(20), default="member")  # owner | admin | member | viewer
    # Per-area access that differs from the role's preset (services/permissions.py); NULL = the preset.
    permissions: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = _created()


class Session(Base):
    __tablename__ = "sessions"
    id: Mapped[uuid.UUID] = _pk()
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[uuid.UUID] = _fk("users.id")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()


class ConnectorCredential(Base):
    __tablename__ = "connector_credentials"
    __table_args__ = (UniqueConstraint("workspace_id", "provider"),)
    id: Mapped[uuid.UUID] = _pk()
    workspace_id: Mapped[uuid.UUID] = _fk("workspaces.id")
    provider: Mapped[str] = mapped_column(String(32))  # shopify | meta
    status: Mapped[str] = mapped_column(String(20), default="connected")
    secrets: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)  # tokens; never returned to the UI
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)  # non-secret fields
    created_by: Mapped[uuid.UUID | None] = _fk("users.id", nullable=True, ondelete="SET NULL")
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[uuid.UUID] = _pk()  # also the LangGraph thread_id
    workspace_id: Mapped[uuid.UUID] = _fk("workspaces.id")
    created_by: Mapped[uuid.UUID | None] = _fk("users.id", nullable=True, ondelete="SET NULL")
    title: Mapped[str] = mapped_column(String(200), default="New chat")
    agent: Mapped[str] = mapped_column(String(40), default="main")
    model: Mapped[str | None] = mapped_column(String(120), nullable=True)  # last model picked for this chat
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Run(Base):
    """One execution of the agent graph: a new user message, or a resume after approval."""

    __tablename__ = "runs"
    id: Mapped[uuid.UUID] = _pk()
    conversation_id: Mapped[uuid.UUID] = _fk("conversations.id")
    workspace_id: Mapped[uuid.UUID] = _fk("workspaces.id")
    created_by: Mapped[uuid.UUID | None] = _fk("users.id", nullable=True, ondelete="SET NULL")
    # queued | running | interrupted | completed | failed | cancelled
    status: Mapped[str] = mapped_column(String(20), default="queued")
    kind: Mapped[str] = mapped_column(String(20), default="message")  # message | resume
    input: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    usage: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = _created()
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (Index("ix_messages_conversation_created", "conversation_id", "created_at"),)
    id: Mapped[uuid.UUID] = _pk()
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE")
    )
    run_id: Mapped[uuid.UUID | None] = _fk("runs.id", nullable=True, ondelete="SET NULL")
    role: Mapped[str] = mapped_column(String(20))  # user | assistant
    content: Mapped[str] = mapped_column(Text, default="")  # plain text (main agent's text for assistant)
    parts: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)  # structured transcript
    meta: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)  # todos snapshot, usage, status
    created_at: Mapped[datetime] = _created()


class Asset(Base):
    """Something the agent made for the merchant: an image, a document, …

    Assets are shown in the asset panel, never inline in the chat. Each change is a new version:
    a `files` row with `asset_id` and `version`; `current_version` is the latest.
    """

    __tablename__ = "assets"
    id: Mapped[uuid.UUID] = _pk()
    workspace_id: Mapped[uuid.UUID] = _fk("workspaces.id")
    conversation_id: Mapped[uuid.UUID | None] = _fk("conversations.id", nullable=True, ondelete="SET NULL")
    created_by: Mapped[uuid.UUID | None] = _fk("users.id", nullable=True, ondelete="SET NULL")
    kind: Mapped[str] = mapped_column(String(20))  # image | document | video
    title: Mapped[str] = mapped_column(String(200))
    current_version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _created()  # set explicitly when a version is added


class File(Base):
    """A stored file (a version of an asset, …). Bytes live in storage; metadata here."""

    __tablename__ = "files"
    id: Mapped[uuid.UUID] = _pk()
    workspace_id: Mapped[uuid.UUID] = _fk("workspaces.id")
    conversation_id: Mapped[uuid.UUID | None] = _fk("conversations.id", nullable=True, ondelete="SET NULL")
    created_by: Mapped[uuid.UUID | None] = _fk("users.id", nullable=True, ondelete="SET NULL")
    asset_id: Mapped[uuid.UUID | None] = _fk("assets.id", nullable=True)
    version: Mapped[int | None] = mapped_column(Integer, nullable=True)  # asset version this file holds
    kind: Mapped[str] = mapped_column(String(20), default="image")
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    storage: Mapped[str] = mapped_column(String(10), default="local")  # local | s3
    storage_key: Mapped[str] = mapped_column(String(500))
    meta: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)  # prompt, model, size, …
    created_at: Mapped[datetime] = _created()


class Approval(Base):
    """A human-in-the-loop interrupt raised by the agent, waiting for the merchant.

    kind="approval": a write tool paused for approve/reject (request = {action_requests, review_configs}).
    kind="question": the agent asked questions with `ask_question` (request = {questions}).
    """

    __tablename__ = "approvals"
    id: Mapped[uuid.UUID] = _pk()
    kind: Mapped[str] = mapped_column(String(20), default="approval", server_default="approval")
    run_id: Mapped[uuid.UUID] = _fk("runs.id")
    conversation_id: Mapped[uuid.UUID] = _fk("conversations.id")
    interrupt_id: Mapped[str] = mapped_column(String(128))
    request: Mapped[dict[str, Any]] = mapped_column(JSONB)  # {action_requests, review_configs}
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | resolved
    decision: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = _created()
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
