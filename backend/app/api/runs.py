import asyncio
import json
import logging
import uuid
from collections.abc import AsyncIterator
from typing import Any, Literal

from fastapi import APIRouter, Header, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError

from app.agent.runner import TERMINAL
from app.api.deps import DB, CurrentUser, require_access
from app.db.models import Approval, Run
from app.db.session import SessionLocal
from app.runtime import get_runtime
from app.services import runs as run_svc

log = logging.getLogger(__name__)
router = APIRouter(tags=["runs"])


async def _run_for_user(db: DB, run_id: uuid.UUID, user: Any, area: str = "chat", level: str = "read") -> Run:
    """The run, if the user's access in its workspace covers what they're about to do with it."""
    run = await db.get(Run, run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Run not found")
    await require_access(db, run.workspace_id, user, area, level)
    return run


@router.get("/runs/{run_id}")
async def get_run(run_id: uuid.UUID, user: CurrentUser, db: DB) -> dict[str, Any]:
    return run_svc.serialize_run(await _run_for_user(db, run_id, user))


@router.get("/runs/{run_id}/events")
async def run_events(
    run_id: uuid.UUID,
    request: Request,
    user: CurrentUser,
    db: DB,
    after: str | None = None,
    last_event_id: str | None = Header(default=None),
) -> StreamingResponse:
    """Server-sent events for one run. Replays from the start (or `Last-Event-ID`) then tails live."""
    await _run_for_user(db, run_id, user)
    await db.close()  # don't hold a DB connection for the life of the stream
    bus = get_runtime().bus
    cursor = last_event_id or after or "0-0"

    async def stream() -> AsyncIterator[str]:
        nonlocal cursor
        yield "retry: 2000\n\n"
        while True:
            if await request.is_disconnected():
                return
            try:
                batch = await bus.read(run_id, cursor)
            except (RedisTimeoutError, RedisConnectionError) as exc:
                # A slow or dropped Redis read must not kill the stream: keep the browser
                # connected and try again from the same cursor.
                log.warning("SSE read for run %s failed (%s); retrying", run_id, exc.__class__.__name__)
                yield ": keep-alive\n\n"
                await asyncio.sleep(1)
                continue
            if not batch:
                if not await bus.exists(run_id):
                    async with SessionLocal() as s:
                        run = await s.get(Run, run_id)
                    if run is None or run.status in TERMINAL:
                        final = {
                            "type": "run.finished",
                            "status": run.status if run else "failed",
                            "message_id": None,
                            "error": run.error if run else None,
                        }
                        yield f"data: {json.dumps(final)}\n\n"
                        return
                yield ": keep-alive\n\n"
                continue
            for eid, event in batch:
                cursor = eid
                yield f"id: {eid}\ndata: {json.dumps(event, default=str)}\n\n"
                if event.get("type") == "run.finished":
                    return

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
    )


@router.post("/runs/{run_id}/cancel")
async def cancel_run(run_id: uuid.UUID, user: CurrentUser, db: DB) -> dict[str, Any]:
    run = await _run_for_user(db, run_id, user, "chat", "write")
    cancelled = get_runtime().tasks.cancel(run.id)
    return {"cancelled": cancelled}


class Decision(BaseModel):
    type: Literal["approve", "edit", "reject"]
    message: str | None = None
    note: str | None = Field(default=None, max_length=2000, description="The merchant's own words on a rejection")
    edited_action: dict[str, Any] | None = None


REJECTED = "The merchant rejected this change, so it wasn't made. Don't retry it as it is."


def _for_agent(decision: Decision) -> dict[str, Any]:
    out = decision.model_dump(exclude_none=True, exclude={"note"})
    if decision.type == "reject":
        note = (decision.note or "").strip()
        out["message"] = f"{REJECTED} Their note: {note}" if note else decision.message or REJECTED
    return out


class DecideIn(BaseModel):
    decisions: list[Decision]


@router.post("/approvals/{approval_id}/decide", status_code=status.HTTP_202_ACCEPTED)
async def decide_approval(approval_id: uuid.UUID, body: DecideIn, user: CurrentUser, db: DB) -> dict[str, Any]:
    approval = await db.get(Approval, approval_id)
    if approval is None or approval.kind != "approval":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Approval not found")
    await _run_for_user(db, approval.run_id, user, "approvals", "write")
    if approval.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, "Already decided")

    actions = approval.request.get("action_requests", [])
    configs = {c.get("action_name"): c for c in approval.request.get("review_configs", [])}
    if len(body.decisions) != len(actions):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Expected {len(actions)} decisions")
    for action, decision in zip(actions, body.decisions, strict=True):
        allowed = configs.get(action.get("name"), {}).get("allowed_decisions", ["approve", "edit", "reject"])
        if decision.type not in allowed:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, f"'{decision.type}' not allowed for {action.get('name')}"
            )

    decisions = [_for_agent(d) for d in body.decisions]
    types = {d["type"] for d in decisions}
    outcome = "approved" if types == {"approve"} else "rejected" if types == {"reject"} else "decided"
    notes = [d.note.strip() for d in body.decisions if d.note and d.note.strip()]
    changes: dict[str, Any] = {"status": outcome, **({"note": " / ".join(notes)} if notes else {})}
    run = await run_svc.resolve_interrupt(db, approval, {"decisions": decisions}, user_id=user.id, part_changes=changes)
    return {"run": run_svc.serialize_run(run) if run else None}


class Answer(BaseModel):
    selected: list[str] = Field(default_factory=list)
    other: str | None = Field(default=None, max_length=4000)
    skipped: bool = False


class AnswerIn(BaseModel):
    answers: list[Answer] = Field(default_factory=list)
    skipped: bool = False


@router.post("/questions/{question_id}/answer", status_code=status.HTTP_202_ACCEPTED)
async def answer_question(question_id: uuid.UUID, body: AnswerIn, user: CurrentUser, db: DB) -> dict[str, Any]:
    row = await db.get(Approval, question_id)
    if row is None or row.kind != "question":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Question not found")
    await _run_for_user(db, row.run_id, user, "chat", "write")
    if row.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, "Already answered")

    questions = row.request.get("questions", [])
    if body.answers and all(a.skipped for a in body.answers):
        body.skipped = True  # skipping each question one by one is skipping them all
    if body.skipped:
        payload: dict[str, Any] = {"skipped": True}
    else:
        if len(body.answers) != len(questions):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Expected {len(questions)} answers")
        answers = []
        for q, a in zip(questions, body.answers, strict=True):
            if a.skipped:
                answers.append({"selected": [], "other": None, "skipped": True})
                continue
            labels = {o["label"] for o in q.get("options", [])}
            selected = [s for s in a.selected if s in labels]
            other = (a.other or "").strip() or None
            if len(selected) != len(a.selected):
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown option")
            if not selected and not other:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Answer '{q.get('header')}' first")
            if not q.get("multi_select") and len(selected) > 1:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"'{q.get('header')}' takes one choice")
            answers.append({"selected": selected, "other": other})
        payload = {"answers": answers}

    run = await run_svc.resolve_interrupt(
        db,
        row,
        payload,
        user_id=user.id,
        part_changes={"status": "skipped" if body.skipped else "answered", "answers": payload.get("answers")},
    )
    return {"run": run_svc.serialize_run(run) if run else None}
