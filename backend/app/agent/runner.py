"""Execute one agent run: stream the graph, publish events, persist the transcript."""

import asyncio
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.types import Command
from sqlalchemy import select

from app.agent.catalog import normalize_model_id
from app.agent.context import RunContext
from app.agent.stream import MAIN, StreamTranslator
from app.agent.transcript import Transcript
from app.config import get_settings
from app.db.models import Approval, Conversation, Message, Run
from app.db.session import SessionLocal
from app.runtime import AppRuntime
from app.services import sandbox_tokens
from app.services.uploads import describe_for_agent
from app.tools.questions import QUESTION_INTERRUPT

log = logging.getLogger(__name__)

TERMINAL = {"completed", "failed", "cancelled", "interrupted"}


def _now() -> datetime:
    return datetime.now(UTC)


def _friendly_error(exc: BaseException) -> str:
    msg = str(exc).strip() or exc.__class__.__name__
    return f"{exc.__class__.__name__}: {msg}"[:800]


def graph_config(conversation_id: uuid.UUID, run: Run) -> dict[str, Any]:
    return {
        "configurable": {"thread_id": str(conversation_id)},
        "recursion_limit": get_settings().agent_recursion_limit,
        "metadata": {"workspace_id": str(run.workspace_id), "run_id": str(run.id)},
        "run_name": "roarr",
    }


def merchant_message(msg: Message | None) -> HumanMessage:
    """The merchant's message as the agent sees it: their text, plus a note naming what they attached
    (by file id). The attachments themselves ride along in `additional_kwargs` so a vision model is
    shown them during this turn (`app/agent/vision.py`) without storing images in the conversation."""
    if msg is None:
        return HumanMessage(content="")
    attached = [p for p in msg.parts or [] if p.get("type") == "attachment"]
    text = "\n\n".join(t for t in (msg.content, describe_for_agent(attached)) if t)
    return HumanMessage(content=text, additional_kwargs={"roarr_attachments": attached} if attached else {})


async def _unanswered_tool_calls(agent: Any, config: dict[str, Any]) -> list[dict[str, Any]]:
    """Tool calls from the last AI message that have no ToolMessage yet (paused for approval)."""
    state = await agent.aget_state(config)
    messages = (state.values or {}).get("messages", [])
    answered = {m.tool_call_id for m in messages if isinstance(m, ToolMessage)}
    last_ai = next((m for m in reversed(messages) if isinstance(m, AIMessage)), None)
    return [tc for tc in (last_ai.tool_calls if last_ai else []) if tc.get("id") not in answered]


async def execute_run(rt: AppRuntime, run_id: uuid.UUID) -> None:
    settings = get_settings()
    async with SessionLocal() as db:
        run = await db.get(Run, run_id)
        if run is None:
            return
        conversation_id = run.conversation_id
        model_id = normalize_model_id(run.model or settings.model)
        run.status, run.started_at, run.model = "running", _now(), model_id
        if run.kind == "message":
            user_msg = await db.get(Message, uuid.UUID(run.input["message_id"]))
            graph_input: Any = {"messages": [merchant_message(user_msg)]}
        else:
            graph_input = Command(resume=run.input["resume"])
        await db.commit()
        sandbox_token = await sandbox_tokens.mint(rt.redis, workspace_id=run.workspace_id, run_id=run.id)
        ctx = RunContext(
            workspace_id=str(run.workspace_id),
            conversation_id=str(conversation_id),
            user_id=str(run.created_by),
            run_id=str(run.id),
            sandbox_token=sandbox_token,
        )
        config = graph_config(conversation_id, run)
        kind = run.kind

    agent = rt.agents.get(model_id)
    translator = StreamTranslator(model_id)
    transcript = Transcript()

    async def emit(event: dict[str, Any]) -> None:
        transcript.apply(event)
        await rt.bus.publish(run_id, event)

    status, error = "completed", None
    approvals: list[Approval] = []
    try:
        await emit(
            {"type": "run.started", "run_id": str(run_id), "conversation_id": str(conversation_id), "kind": kind}
        )
        if kind == "resume":
            for ev in translator.seed_tool_calls(MAIN, await _unanswered_tool_calls(agent, config)):
                await emit(ev)

        async for raw in agent.astream_events(graph_input, config, context=ctx, version="v2"):
            for ev in translator.handle(raw):
                await emit(ev)

        state = await agent.aget_state(config)
        for ev in translator.reconcile((state.values or {}).get("messages", [])):
            await emit(ev)
        if state.interrupts:
            status = "interrupted"
            async with SessionLocal() as db:
                for intr in state.interrupts:
                    value = intr.value if isinstance(intr.value, dict) else {"value": intr.value}
                    kind = "question" if value.get("type") == QUESTION_INTERRUPT else "approval"
                    approval = Approval(
                        run_id=run_id, conversation_id=conversation_id, interrupt_id=intr.id, request=value, kind=kind
                    )
                    db.add(approval)
                    approvals.append(approval)
                await db.commit()
            for a in approvals:
                if a.kind == "question":
                    await emit(
                        {
                            "type": "question.required",
                            "question_id": str(a.id),
                            "interrupt_id": a.interrupt_id,
                            "questions": a.request.get("questions", []),
                        }
                    )
                    continue
                await emit(
                    {
                        "type": "approval.required",
                        "approval_id": str(a.id),
                        "interrupt_id": a.interrupt_id,
                        "action_requests": a.request.get("action_requests", []),
                        "review_configs": a.request.get("review_configs", []),
                    }
                )
    except asyncio.CancelledError:
        status = "cancelled"
    except Exception as exc:
        log.exception("run %s failed", run_id)
        status, error = "failed", _friendly_error(exc)
        await emit({"type": "error", "message": error})
    finally:
        await sandbox_tokens.revoke(rt.redis, sandbox_token)
        await emit({"type": "usage", **translator.usage})
        transcript.finalize(status)
        message_id = None
        async with SessionLocal() as db:
            run = await db.get(Run, run_id)
            if run is not None:
                run.status, run.error, run.usage, run.finished_at = status, error, translator.usage, _now()
            if transcript.parts:
                msg = Message(
                    conversation_id=conversation_id,
                    run_id=run_id,
                    role="assistant",
                    content=transcript.text(),
                    parts=transcript.parts,
                    meta={"todos": transcript.todos, "status": status, "usage": translator.usage, "model": model_id},
                )
                db.add(msg)
                await db.flush()
                message_id = str(msg.id)
            conv = await db.get(Conversation, conversation_id)
            if conv is not None:
                conv.updated_at = _now()
            await db.commit()
        await rt.bus.publish(
            run_id, {"type": "run.finished", "status": status, "message_id": message_id, "error": error}
        )
        await rt.bus.expire(run_id, settings.run_event_ttl_seconds)


async def fail_orphaned_runs(rt: AppRuntime) -> None:
    """Runs left queued/running by a previous process can't continue — close them out."""
    async with SessionLocal() as db:
        rows = (await db.scalars(select(Run).where(Run.status.in_(["queued", "running"])))).all()
        for run in rows:
            run.status, run.error, run.finished_at = "failed", "Interrupted by a server restart", _now()
        await db.commit()
    for run in rows:
        await rt.bus.publish(run.id, {"type": "error", "message": "Interrupted by a server restart"})
        await rt.bus.publish(
            run.id,
            {
                "type": "run.finished",
                "status": "failed",
                "message_id": None,
                "error": "Interrupted by a server restart",
            },
        )
