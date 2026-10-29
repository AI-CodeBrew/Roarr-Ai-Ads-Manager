"""Creating runs and starting them."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Approval, Message, Run

ACTIVE = ("queued", "running")


async def active_run(db: AsyncSession, conversation_id: uuid.UUID) -> Run | None:
    return await db.scalar(
        select(Run)
        .where(Run.conversation_id == conversation_id, Run.status.in_(ACTIVE))
        .order_by(Run.created_at.desc())
    )


async def pending_approvals(db: AsyncSession, conversation_id: uuid.UUID, kind: str | None = None) -> list[Approval]:
    """Pending interrupts for a conversation: approval cards and/or questions."""
    q = select(Approval).where(Approval.conversation_id == conversation_id, Approval.status == "pending")
    if kind:
        q = q.where(Approval.kind == kind)
    return list((await db.scalars(q.order_by(Approval.created_at))).all())


async def _update_part(db: AsyncSession, row: Approval, **changes: Any) -> None:
    """Reflect the merchant's decision on the card stored in the assistant message."""
    key, value = ("question_id", str(row.id)) if row.kind == "question" else ("approval_id", str(row.id))
    msg = await db.scalar(select(Message).where(Message.run_id == row.run_id, Message.role == "assistant"))
    if msg is None:
        return
    parts = [dict(p) for p in msg.parts or []]
    for p in parts:
        if p.get(key) == value:
            p.update(changes)
    msg.parts = parts


async def resolve_interrupt(
    db: AsyncSession, row: Approval, payload: dict[str, Any], *, user_id: uuid.UUID, part_changes: dict[str, Any]
) -> Run | None:
    """Record the merchant's response; once every interrupt of that run is resolved, start the resume run."""
    row.status, row.decision, row.resolved_at = "resolved", payload, datetime.now(UTC)
    await _update_part(db, row, **part_changes)
    others = [a for a in await pending_approvals(db, row.conversation_id) if a.id != row.id and a.run_id == row.run_id]
    if others:
        await db.commit()
        return None
    await db.flush()
    run = await db.get(Run, row.run_id)
    resolved = (await db.scalars(select(Approval).where(Approval.run_id == row.run_id))).all()
    new_run = Run(
        conversation_id=row.conversation_id,
        workspace_id=run.workspace_id if run else None,
        created_by=user_id,
        kind="resume",
        input={
            "resume": {a.interrupt_id: a.decision for a in resolved if a.decision is not None},
            "interrupt_ids": [str(a.id) for a in resolved],
        },
        status="queued",
        model=run.model if run else None,
    )
    db.add(new_run)
    await db.commit()
    await db.refresh(new_run)
    start(new_run)
    return new_run


def start(run: Run) -> None:
    from app.agent.runner import execute_run
    from app.runtime import get_runtime

    rt = get_runtime()
    rt.tasks.start(run.id, execute_run(rt, run.id))


def serialize_run(run: Run) -> dict[str, Any]:
    return {
        "id": str(run.id),
        "conversation_id": str(run.conversation_id),
        "status": run.status,
        "kind": run.kind,
        "model": run.model,
        "usage": run.usage or {},
        "error": run.error,
        "created_at": run.created_at.isoformat() if run.created_at else None,
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
    }


def serialize_approval(a: Approval) -> dict[str, Any]:
    return {
        "id": str(a.id),
        "kind": a.kind,
        "questions": (a.request or {}).get("questions", []),
        "run_id": str(a.run_id),
        "interrupt_id": a.interrupt_id,
        "action_requests": (a.request or {}).get("action_requests", []),
        "review_configs": (a.request or {}).get("review_configs", []),
        "status": a.status,
        "decision": a.decision,
    }


async def conversation_usage(db: AsyncSession, conversation_id: Any) -> dict[str, Any]:
    """Totals over finished runs (the live run is added by the client from its stream)."""
    runs = (
        await db.scalars(
            select(Run)
            .where(Run.conversation_id == conversation_id, Run.status.notin_(ACTIVE))
            .order_by(Run.created_at)
        )
    ).all()
    out: dict[str, Any] = {
        "cost_usd": 0.0,
        "input_tokens": 0,
        "output_tokens": 0,
        "model_calls": 0,
        "context_tokens": 0,
        "context_window": None,
        "model": None,
    }
    for run in runs:
        u = run.usage or {}
        out["cost_usd"] += float(u.get("cost_usd") or 0)
        out["input_tokens"] += int(u.get("input_tokens") or 0)
        out["output_tokens"] += int(u.get("output_tokens") or 0)
        out["model_calls"] += int(u.get("model_calls") or 0)
        if u.get("context_tokens"):
            out["context_tokens"], out["context_window"], out["model"] = (
                int(u["context_tokens"]),
                u.get("context_window"),
                run.model,
            )
    return out


async def workspace_usage(db: AsyncSession, workspace_id: Any) -> dict[str, Any]:
    since = datetime.now(UTC) - timedelta(days=30)
    rows = (
        await db.execute(select(Run.usage, Run.created_at, Run.model).where(Run.workspace_id == workspace_id))
    ).all()

    def cost(u: Any, key: str = "cost_usd") -> float:
        return float((u or {}).get(key) or 0)

    recent = [(u, t, m) for u, t, m in rows if t and t >= since]
    by_model: dict[str, dict[str, Any]] = {}
    for u, _, m in recent:
        row = by_model.setdefault(
            m or "unknown", {"model": m or "unknown", "cost_usd": 0.0, "runs": 0, "input_tokens": 0, "output_tokens": 0}
        )
        row["cost_usd"] += cost(u)
        row["runs"] += 1
        row["input_tokens"] += int((u or {}).get("input_tokens") or 0)
        row["output_tokens"] += int((u or {}).get("output_tokens") or 0)
    return {
        "cost_usd_total": sum(cost(u) for u, _, _ in rows),
        "runs_total": len(rows),
        "cost_usd_30d": sum(cost(u) for u, _, _ in recent),
        "model_cost_usd_30d": sum(cost(u, "model_cost_usd") for u, _, _ in recent),
        "tool_cost_usd_30d": sum(cost(u, "tool_cost_usd") for u, _, _ in recent),
        "runs_30d": len(recent),
        "by_model_30d": sorted(by_model.values(), key=lambda r: -r["cost_usd"]),
    }
