import asyncio
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import catalog
from app.api.deps import DB, ChatRead, ChatWrite, CurrentUser
from app.db.models import Approval, Conversation, File, Message, Run
from app.runtime import get_runtime
from app.services import assets as asset_svc
from app.services import runs as run_svc
from app.services import uploads

router = APIRouter(prefix="/workspaces/{workspace_id}/conversations", tags=["conversations"])


class CreateConversationIn(BaseModel):
    title: str | None = Field(default=None, max_length=200)


class UpdateConversationIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class SendMessageIn(BaseModel):
    content: str = Field(default="", max_length=50_000)
    model: str | None = Field(
        default=None,
        description='"auto" (cheapest available) or "provider:model"; defaults to the chat\'s preference',
    )
    attachments: list[uuid.UUID] = Field(
        default_factory=list, max_length=uploads.MAX_ATTACHMENTS, description="File ids from POST .../uploads"
    )


def _conv(c: Conversation) -> dict[str, Any]:
    return {
        "id": str(c.id),
        "title": c.title,
        "agent": c.agent,
        "model": c.model,
        "created_at": c.created_at.isoformat(),
        "updated_at": c.updated_at.isoformat() if c.updated_at else None,
    }


def _msg(m: Message) -> dict[str, Any]:
    return {
        "id": str(m.id),
        "role": m.role,
        "content": m.content,
        "parts": m.parts or [],
        "meta": m.meta or {},
        "run_id": str(m.run_id) if m.run_id else None,
        "created_at": m.created_at.isoformat(),
    }


async def _get_conversation(db: DB, ws_id: uuid.UUID, conversation_id: uuid.UUID) -> Conversation:
    conv = await db.scalar(
        select(Conversation).where(Conversation.id == conversation_id, Conversation.workspace_id == ws_id)
    )
    if conv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    return conv


@router.get("")
async def list_conversations(ws: ChatRead, db: DB) -> list[dict[str, Any]]:
    rows = await db.scalars(
        select(Conversation)
        .where(Conversation.workspace_id == ws.id)
        .order_by(Conversation.updated_at.desc())
        .limit(200)
    )
    running = set(
        await db.scalars(
            select(Run.conversation_id).where(Run.workspace_id == ws.id, Run.status.in_(("queued", "running")))
        )
    )
    return [{**_conv(c), "running": c.id in running} for c in rows]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_conversation(body: CreateConversationIn, ws: ChatWrite, user: CurrentUser, db: DB) -> dict[str, Any]:
    conv = Conversation(workspace_id=ws.id, created_by=user.id, title=body.title or "New chat")
    db.add(conv)
    await db.commit()
    await db.refresh(conv)
    return _conv(conv)


@router.get("/{conversation_id}")
async def get_conversation(conversation_id: uuid.UUID, ws: ChatRead, db: DB) -> dict[str, Any]:
    conv = await _get_conversation(db, ws.id, conversation_id)
    messages = await db.scalars(
        select(Message).where(Message.conversation_id == conv.id).order_by(Message.created_at, Message.id)
    )
    active = await run_svc.active_run(db, conv.id)
    approvals = await run_svc.pending_approvals(db, conv.id, kind="approval")
    questions = await run_svc.pending_approvals(db, conv.id, kind="question")
    return {
        **_conv(conv),
        "messages": [_msg(m) for m in messages],
        "active_run": run_svc.serialize_run(active) if active else None,
        "usage": await run_svc.conversation_usage(db, conv.id),
        "pending_approvals": [run_svc.serialize_approval(a) for a in approvals],
        "pending_questions": [run_svc.serialize_approval(q) for q in questions],
        "assets": await asset_svc.conversation_assets(db, conv.id),
    }


@router.patch("/{conversation_id}")
async def update_conversation(
    conversation_id: uuid.UUID, body: UpdateConversationIn, ws: ChatWrite, db: DB
) -> dict[str, Any]:
    conv = await _get_conversation(db, ws.id, conversation_id)
    conv.title = body.title.strip()
    await db.commit()
    await db.refresh(conv)
    return _conv(conv)


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(conversation_id: uuid.UUID, ws: ChatWrite, db: DB) -> None:
    conv = await _get_conversation(db, ws.id, conversation_id)
    rt = get_runtime()
    if active := await run_svc.active_run(db, conv.id):
        rt.tasks.cancel(active.id)
        await rt.tasks.wait(active.id)
    await rt.checkpointer.adelete_thread(str(conv.id))
    if rt.sandboxes is not None:
        await asyncio.to_thread(rt.sandboxes.remove, str(conv.id))
    await db.delete(conv)
    await db.commit()


def _user_parts(content: str, attached: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [*([{"type": "text", "text": content}] if content else []), *attached]


async def _attachments(db: AsyncSession, conv: Conversation, ids: list[uuid.UUID]) -> list[dict[str, Any]]:
    """The message's attachments as parts, in the order sent. Each must be an upload in this workspace."""
    parts = []
    for file_id in dict.fromkeys(ids):
        row = await db.get(File, file_id)
        if row is None or row.workspace_id != conv.workspace_id or row.kind != "upload":
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "An attachment wasn't found; attach it again.")
        row.conversation_id = conv.id
        parts.append(uploads.attachment_part(row))
    return parts


async def _reply_to_questions(
    db: AsyncSession,
    conv: Conversation,
    pending: list[Approval],
    content: str,
    attached: list[dict[str, Any]],
    user_id: uuid.UUID,
) -> dict[str, Any]:
    msg = Message(conversation_id=conv.id, role="user", content=content, parts=_user_parts(content, attached))
    db.add(msg)
    await db.flush()
    reply = "\n\n".join(t for t in (content, uploads.describe_for_agent(attached)) if t)
    run = None
    for row in pending:
        run = (
            await run_svc.resolve_interrupt(
                db, row, {"reply": reply}, user_id=user_id, part_changes={"status": "replied"}
            )
            or run
        )
    if run is None:  # can't happen (resolving every pending question starts the resume run), but be safe
        raise HTTPException(status.HTTP_409_CONFLICT, "Answer the question first")
    msg.run_id = run.id
    await db.commit()
    await db.refresh(msg)
    await db.refresh(conv)
    return {"message": _msg(msg), "run": run_svc.serialize_run(run), "conversation": _conv(conv)}


@router.post("/{conversation_id}/messages", status_code=status.HTTP_202_ACCEPTED)
async def send_message(
    conversation_id: uuid.UUID, body: SendMessageIn, ws: ChatWrite, user: CurrentUser, db: DB
) -> dict[str, Any]:
    conv = await _get_conversation(db, ws.id, conversation_id)
    if await run_svc.active_run(db, conv.id):
        raise HTTPException(status.HTTP_409_CONFLICT, "The agent is still working on the previous message")
    content = body.content.strip()
    if not content and not body.attachments:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Write a message or attach a file")
    pending = await run_svc.pending_approvals(db, conv.id)
    if any(p.kind != "question" for p in pending):
        raise HTTPException(status.HTTP_409_CONFLICT, "Approve or reject the pending action first")
    attached = await _attachments(db, conv, body.attachments)
    if pending:
        # The merchant closed the question card and typed instead: their message is the answer.
        return await _reply_to_questions(db, conv, pending, content, attached, user.id)

    # `auto` (or empty): pick the cheapest available chat model. A concrete pick sticks on the chat.
    requested = body.model if body.model is not None else conv.model
    preference = catalog.normalize_model_id(requested) if requested else catalog.AUTO_MODEL
    model_id = await catalog.resolve_model_id(preference)
    if problem := await catalog.check_selectable(model_id):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, problem)

    first_message = not await db.scalar(select(Message.id).where(Message.conversation_id == conv.id).limit(1))
    msg = Message(conversation_id=conv.id, role="user", content=content, parts=_user_parts(content, attached))
    db.add(msg)
    await db.flush()
    run = Run(
        conversation_id=conv.id,
        workspace_id=ws.id,
        created_by=user.id,
        kind="message",
        input={"message_id": str(msg.id)},
        status="queued",
        model=model_id,
    )
    db.add(run)
    await db.flush()
    msg.run_id = run.id
    # Keep Auto on the conversation so later messages can re-pick if keys change; lock when user picks.
    conv.model = preference if preference == catalog.AUTO_MODEL else model_id
    if first_message and conv.title == "New chat":
        kinds = {p["kind"] for p in attached}
        shared = "a video" if kinds == {"video"} else "an image" if kinds == {"image"} else "files"
        conv.title = content.splitlines()[0][:80] if content else f"Shared {shared}"
    await db.commit()
    await db.refresh(msg)
    await db.refresh(run)
    await db.refresh(conv)
    run_svc.start(run)
    return {"message": _msg(msg), "run": run_svc.serialize_run(run), "conversation": _conv(conv)}
