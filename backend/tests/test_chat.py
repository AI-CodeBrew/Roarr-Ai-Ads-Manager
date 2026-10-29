import asyncio
from typing import Any

from deepagents import create_deep_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import tool

from app.agent.context import RunContext
from app.agent.factory import build_agent
from app.agent.scripted import ScriptedDemoModel
from app.runtime import get_runtime
from tests.conftest import read_events, read_events_with_ids, signup


async def _setup(client) -> tuple[str, str]:
    ws = (await signup(client))["workspaces"][0]["id"]
    conv = (await client.post(f"/api/workspaces/{ws}/conversations", json={})).json()
    return ws, conv["id"]


async def _send(client, ws: str, conv: str, text: str) -> dict[str, Any]:
    r = await client.post(f"/api/workspaces/{ws}/conversations/{conv}/messages", json={"content": text})
    assert r.status_code == 202, r.text
    return r.json()


async def test_full_turn_streams_todos_subagents_and_persists(client):
    ws, conv = await _setup(client)
    sent = await _send(client, ws, conv, "Plan a Black Friday campaign")
    assert sent["conversation"]["title"] == "Plan a Black Friday campaign"
    events = await read_events(client, sent["run"]["id"])
    types = [e["type"] for e in events]

    assert types[0] == "run.started" and types[-1] == "run.finished"
    assert events[-1]["status"] == "completed"
    assert "reasoning.delta" in types and "message.delta" in types

    subs = [e for e in events if e["type"] == "subagent.started"]
    assert len(subs) == 2 and all(s["agent"] == "main" for s in subs)
    sub_ids = {s["id"] for s in subs}
    finished = {e["id"] for e in events if e["type"] == "subagent.finished" and e["ok"]}
    assert finished == sub_ids

    # Subagent activity is attributed to the right subagent, not to main.
    sub_tools = [e for e in events if e["type"] == "tool.called" and e["name"] == "ls"]
    assert {e["agent"] for e in sub_tools} == sub_ids
    sub_text = [e for e in events if e["type"] == "message.delta" and e["agent"] in sub_ids]
    assert sub_text

    todos = [e for e in events if e["type"] == "todos.updated"]
    assert todos[-1]["todos"][-1]["status"] == "completed"

    detail = (await client.get(f"/api/workspaces/{ws}/conversations/{conv}")).json()
    assert detail["active_run"] is None
    user, assistant = detail["messages"]
    assert user["role"] == "user" and assistant["role"] == "assistant"
    assert "Summary" in assistant["content"]
    assert all(t["status"] == "completed" for t in assistant["meta"]["todos"])
    sub_parts = [p for p in assistant["parts"] if p["type"] == "subagent"]
    assert len(sub_parts) == 2
    for sp in sub_parts:
        assert sp["status"] == "done"
        assert any(p["type"] == "tool" and p["name"] == "ls" and p["status"] == "done" for p in sp["parts"])
        assert any(p["type"] == "text" for p in sp["parts"])
    assert not [p for p in assistant["parts"] if p["type"] == "tool" and p["name"] == "ls"]  # not leaked to main

    # Second turn continues the same thread.
    sent2 = await _send(client, ws, conv, "Thanks, now shorter")
    events2 = await read_events(client, sent2["run"]["id"])
    assert events2[-1]["status"] == "completed"
    assert len((await client.get(f"/api/workspaces/{ws}/conversations/{conv}")).json()["messages"]) == 4


async def test_stream_resumes_from_last_event_id(client):
    ws, conv = await _setup(client)
    run_id = (await _send(client, ws, conv, "hello"))["run"]["id"]
    full = await read_events_with_ids(client, run_id)
    cut_id, _ = full[10]
    rest = await read_events(client, run_id, headers={"Last-Event-ID": cut_id})
    assert rest == [e for _, e in full[11:]]


async def test_rejects_message_while_running_and_cancel(client):
    ws, conv = await _setup(client)
    rt = get_runtime()
    rt.agents.override = build_agent(checkpointer=rt.checkpointer, store=rt.store, model=ScriptedDemoModel(delay=0.05))
    try:
        run_id = (await _send(client, ws, conv, "long task"))["run"]["id"]
        await asyncio.sleep(0.3)
        busy = await client.post(f"/api/workspaces/{ws}/conversations/{conv}/messages", json={"content": "again"})
        assert busy.status_code == 409
        assert (await client.post(f"/api/runs/{run_id}/cancel")).json()["cancelled"] is True
        events = await read_events(client, run_id)
        assert events[-1]["type"] == "run.finished" and events[-1]["status"] == "cancelled"
        assert (await client.get(f"/api/runs/{run_id}")).json()["status"] == "cancelled"
        # The partial answer is kept, and nothing is left spinning.
        detail = (await client.get(f"/api/workspaces/{ws}/conversations/{conv}")).json()
        assert detail["messages"][-1]["meta"]["status"] == "cancelled"
        assert '"running"' not in str(detail["messages"][-1]["parts"]).replace("'", '"')
    finally:
        rt.agents.override = None


# --- approvals (human-in-the-loop) -----------------------------------------------------------


@tool
def apply_discount(code: str, percent: int) -> str:
    """Create a store-wide discount code."""
    return f"Created {code} for {percent}% off"


class DiscountModel(BaseChatModel):
    @property
    def _llm_type(self) -> str:
        return "discount-test"

    def bind_tools(self, tools, **kw):  # type: ignore[no-untyped-def]
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kw):  # type: ignore[no-untyped-def]
        done = [m for m in messages if m.type == "tool" and m.name == "apply_discount"]
        if done:
            msg = AIMessage(content=f"Result: {done[-1].content}")
        else:
            msg = AIMessage(
                content="Creating the discount.",
                tool_calls=[{"name": "apply_discount", "args": {"code": "BF20", "percent": 20}, "id": "call_disc1"}],
            )
        return ChatResult(generations=[ChatGeneration(message=msg)])


def _approval_agent():  # type: ignore[no-untyped-def]
    rt = get_runtime()
    return create_deep_agent(
        model=DiscountModel(),
        tools=[apply_discount],
        checkpointer=rt.checkpointer,
        store=rt.store,
        context_schema=RunContext,
        interrupt_on={"apply_discount": {"allowed_decisions": ["approve", "reject"]}},
    )


async def test_approval_approve_and_reject(client):
    rt = get_runtime()
    rt.agents.override = _approval_agent()
    try:
        ws, conv = await _setup(client)
        run_id = (await _send(client, ws, conv, "make a 20% code"))["run"]["id"]
        events = await read_events(client, run_id)
        assert events[-1]["status"] == "interrupted"
        req = next(e for e in events if e["type"] == "approval.required")
        assert req["action_requests"][0]["name"] == "apply_discount"

        detail = (await client.get(f"/api/workspaces/{ws}/conversations/{conv}")).json()
        assert len(detail["pending_approvals"]) == 1
        parts = detail["messages"][-1]["parts"]
        assert any(p["type"] == "tool" and p["status"] == "awaiting_approval" for p in parts)
        blocked = await client.post(f"/api/workspaces/{ws}/conversations/{conv}/messages", json={"content": "hi"})
        assert blocked.status_code == 409

        bad = await client.post(f"/api/approvals/{req['approval_id']}/decide", json={"decisions": [{"type": "edit"}]})
        assert bad.status_code == 422
        r = await client.post(f"/api/approvals/{req['approval_id']}/decide", json={"decisions": [{"type": "approve"}]})
        assert r.status_code == 202, r.text
        resumed = await read_events(client, r.json()["run"]["id"])
        assert resumed[-1]["status"] == "completed"
        result = next(e for e in resumed if e["type"] == "tool.result")
        assert result["id"] == "call_disc1" and "Created BF20" in result["output"]

        # Reject path in a fresh conversation
        conv2 = (await client.post(f"/api/workspaces/{ws}/conversations", json={})).json()["id"]
        run2 = (await _send(client, ws, conv2, "again"))["run"]["id"]
        req2 = next(e for e in await read_events(client, run2) if e["type"] == "approval.required")
        r2 = await client.post(
            f"/api/approvals/{req2['approval_id']}/decide",
            json={"decisions": [{"type": "reject", "note": "Not now, wait for Eid"}]},
        )
        resumed2 = await read_events(client, r2.json()["run"]["id"])
        res2 = next(e for e in resumed2 if e["type"] == "tool.result")
        assert "Created" not in res2["output"]
        assert "rejected this change" in res2["output"] and "Their note: Not now, wait for Eid" in res2["output"]
        assert resumed2[-1]["status"] == "completed"
        detail2 = (await client.get(f"/api/workspaces/{ws}/conversations/{conv2}")).json()
        approval_part = next(p for m in detail2["messages"] for p in m["parts"] if p["type"] == "approval")
        assert approval_part["status"] == "rejected" and approval_part["note"] == "Not now, wait for Eid"
    finally:
        rt.agents.override = None


async def test_stream_survives_redis_read_timeouts(client, monkeypatch):
    """Regression: redis-py 8's 5s default socket timeout killed SSE streams during long pauses."""
    from redis.exceptions import TimeoutError as RedisTimeoutError

    rt = get_runtime()
    assert rt.redis.connection_pool.connection_kwargs["socket_timeout"] * 1000 > rt.bus.BLOCK_MS

    ws, conv = await _setup(client)
    run_id = (await _send(client, ws, conv, "hello"))["run"]["id"]
    real_read, failures = rt.bus.read, {"n": 0}

    async def flaky_read(*args, **kwargs):
        if failures["n"] < 2:
            failures["n"] += 1
            raise RedisTimeoutError("Timeout reading from localhost:6380")
        return await real_read(*args, **kwargs)

    monkeypatch.setattr(rt.bus, "read", flaky_read)
    events = await read_events(client, run_id)
    assert failures["n"] == 2
    assert events[0]["type"] == "run.started" and events[-1]["status"] == "completed"
