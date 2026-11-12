"""Translate LangGraph `astream_events(version="v2")` into the app's run events.

Run events (every event has `type`; `agent` is "main" or the id of the `task`
tool call that spawned a subagent):

    run.started        {run_id, conversation_id, kind}
    message.delta      {agent, text}
    reasoning.delta    {agent, text}
    tool.called        {agent, id, name, args}
    tool.result        {agent, id, ok, output}
    subagent.started   {agent, id, subagent_type, description}
    subagent.finished  {agent, id, ok, output}
    todos.updated      {agent, todos: [{content, status}]}
    approval.required  {approval_id, interrupt_id, action_requests, review_configs}
    asset.created      {agent, asset: {id, kind, title, version, file_id, url, content_type, filename}}
    asset.updated      {agent, asset: {…}}  a new version of an existing asset
    usage              {input_tokens, output_tokens, cache_*_tokens, model_calls, cost_usd,
                        model_cost_usd, tool_cost_usd, context_tokens, context_window}
                       cumulative for the run; sent after every model call and tool cost
    error              {message}
    run.finished       {status, message_id, error}

Subagent attribution: the `task` tool runs a nested graph. Every event from inside
it carries a checkpoint namespace that starts with the `task` tool's own namespace,
so we map namespace prefix → subagent id. Works for nested subagents too.
"""

import json
import uuid
from collections import defaultdict
from typing import Any

from langchain_core.messages import BaseMessage, ToolMessage
from langgraph.errors import GraphBubbleUp
from langgraph.types import Command

from app.agent.catalog import spec_for
from app.agent.usage import cache_tokens, call_cost, empty_usage
from app.services.assets import ASSET_EVENT

# LangChain's `ls_provider` -> our catalog provider id.
_LS_PROVIDERS = {"openai": "openai", "anthropic": "anthropic", "google_genai": "google", "deepseek": "deepseek"}

MAIN = "main"
COST_EVENT = "roarr_cost"  # tools report external costs (e.g. Exa) with adispatch_custom_event
MAX_OUTPUT_CHARS = 8000


def text_of(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        out = []
        for block in content:
            if isinstance(block, str):
                out.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                out.append(block.get("text", ""))
        return "".join(out)
    return str(content)


def _truncate(s: str) -> str:
    return s if len(s) <= MAX_OUTPUT_CHARS else s[:MAX_OUTPUT_CHARS] + f"\n… ({len(s) - MAX_OUTPUT_CHARS} more chars)"


def _canon(args: Any) -> str:
    try:
        return json.dumps(args, sort_keys=True, default=str)
    except TypeError:
        return str(args)


class StreamTranslator:
    def __init__(self, model_id: str | None = None) -> None:
        self.model_id = model_id
        self._subagent_scope: dict[str, str] = {}  # checkpoint ns of a `task` call → subagent id
        self._pending: dict[str, list[dict[str, Any]]] = defaultdict(list)  # agent → calls not yet started
        self._running: dict[str, tuple[str, str, str]] = {}  # tool checkpoint ns → (agent, call id, name)
        self._streamed: set[str] = set()  # model run ids that produced stream chunks
        # agent → (reasoning block, summary part) last streamed. OpenAI streams a reasoning summary as
        # several parts ("**Title**\n\nText"); each new part needs a paragraph break before it.
        self._summary_part: dict[str, tuple[Any, Any]] = {}
        self._summary_break: set[str] = set()  # agents whose next summary text starts a new part
        self.usage: dict[str, Any] = empty_usage(model_id)

    # -- attribution -------------------------------------------------------
    def agent_for(self, ns: str) -> str:
        parts = ns.split("|") if ns else []
        for end in range(len(parts) - 1, 0, -1):
            sub = self._subagent_scope.get("|".join(parts[:end]))
            if sub:
                return sub
        return MAIN

    # -- public ------------------------------------------------------------
    def seed_tool_calls(self, agent: str, calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Register calls the model emitted in a previous run (e.g. paused for approval)."""
        return [ev for c in calls for ev in self._register_call(agent, c)]

    def reconcile(self, messages: list[Any]) -> list[dict[str, Any]]:
        """Close calls answered without the tool running (e.g. rejected at approval)."""
        answers = {m.tool_call_id: m for m in messages if isinstance(m, ToolMessage)}
        events: list[dict[str, Any]] = []
        for agent, queue in self._pending.items():
            for call in list(queue):
                msg = answers.get(call["id"])
                if msg is None:
                    continue
                queue.remove(call)
                kind = "subagent.finished" if call["name"] == "task" else "tool.result"
                ok = getattr(msg, "status", "success") != "error"
                events.append(
                    {
                        "type": kind,
                        "agent": agent,
                        "id": call["id"],
                        "ok": ok,
                        "output": _truncate(text_of(msg.content)),
                    }
                )
        return events

    def handle(self, ev: dict[str, Any]) -> list[dict[str, Any]]:
        kind = ev.get("event")
        meta = ev.get("metadata") or {}
        ns = meta.get("langgraph_checkpoint_ns") or meta.get("checkpoint_ns") or ""
        is_agent_model = meta.get("langgraph_node") == "model"

        if kind == "on_chat_model_stream" and is_agent_model:
            deltas = self._deltas(self.agent_for(ns), ev["data"].get("chunk"))
            if deltas:
                self._streamed.add(ev.get("run_id", ""))
            return deltas
        if kind == "on_chat_model_end":
            out = ev["data"].get("output")
            agent = self.agent_for(ns)
            self._count_usage(out, main_context=is_agent_model and agent == MAIN, model_id=self._model_of(meta))
            usage_event = {"type": "usage", **self.usage}
            if is_agent_model and isinstance(out, BaseMessage):
                # Models that don't stream: emit their text in one piece.
                events = [] if ev.get("run_id", "") in self._streamed else self._deltas(agent, out)
                self._streamed.discard(ev.get("run_id", ""))
                calls = [e for tc in getattr(out, "tool_calls", None) or [] for e in self._register_call(agent, tc)]
                return [*events, *calls, usage_event]
            return [usage_event]
        if kind == "on_custom_event" and ev.get("name") == COST_EVENT:
            usd = float((ev.get("data") or {}).get("usd") or 0)
            self.usage["tool_cost_usd"] += usd
            self.usage["cost_usd"] += usd
            return [{"type": "usage", **self.usage}]
        if kind == "on_custom_event" and ev.get("name") == ASSET_EVENT:
            data = ev.get("data") or {}
            event_type = "asset.created" if data.get("created") else "asset.updated"
            return [{"type": event_type, "agent": self.agent_for(ns), "asset": data.get("asset") or {}}]
        if kind == "on_tool_start":
            return self._tool_start(ns, ev)
        if kind == "on_tool_end":
            return self._tool_end(ns, ev.get("data", {}).get("output"))
        if kind == "on_tool_error":
            return self._tool_error(ns, ev.get("data", {}).get("error"))
        return []

    # -- internals ---------------------------------------------------------
    def _deltas(self, agent: str, chunk: Any) -> list[dict[str, Any]]:
        if chunk is None:
            return []
        content = getattr(chunk, "content", None)
        events: list[dict[str, Any]] = []
        if isinstance(content, str):
            if content:
                events.append({"type": "message.delta", "agent": agent, "text": content})
            return events
        for block in content or []:
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            if btype == "text" and block.get("text"):
                events.append({"type": "message.delta", "agent": agent, "text": block["text"]})
            elif btype == "thinking" and block.get("thinking"):
                events.append({"type": "reasoning.delta", "agent": agent, "text": block["thinking"]})
            elif btype == "reasoning":
                text = block.get("reasoning") or self._summary_text(agent, block)
                if text:
                    events.append({"type": "reasoning.delta", "agent": agent, "text": text})
        return events

    def _summary_text(self, agent: str, block: dict[str, Any]) -> str:
        """Text of a reasoning summary chunk, with a paragraph break where a new summary part starts
        (otherwise "…to do here!**Analyzing attribution windows**" runs together)."""
        pieces: list[str] = []
        for part in block.get("summary") or []:
            if not isinstance(part, dict):
                continue
            key = (block.get("index"), part.get("index"))
            if self._summary_part.get(agent) not in (None, key):
                self._summary_break.add(agent)
            self._summary_part[agent] = key
            text = part.get("text") or ""
            if text:
                if agent in self._summary_break:
                    pieces.append("\n\n")
                    self._summary_break.discard(agent)
                pieces.append(text)
        return "".join(pieces)

    def _model_of(self, meta: dict[str, Any]) -> str | None:
        """The catalog id of the model that made this call: a helper can run on another model
        (the image and video directors on Luna) than the chat, so each call is priced at its own model's rate."""
        provider = _LS_PROVIDERS.get(str(meta.get("ls_provider") or ""))
        name = str(meta.get("ls_model_name") or "")
        if provider and name and spec_for(f"{provider}:{name}") is not None:
            return f"{provider}:{name}"
        return self.model_id

    def _count_usage(self, out: Any, *, main_context: bool, model_id: str | None = None) -> None:
        usage = getattr(out, "usage_metadata", None) or {}
        cache_read, cache_write, cache_write_1h = cache_tokens(usage.get("input_token_details") or {})
        u = self.usage
        u["model_calls"] += 1
        u["input_tokens"] += int(usage.get("input_tokens") or 0)
        u["output_tokens"] += int(usage.get("output_tokens") or 0)
        u["cache_read_tokens"] += cache_read
        u["cache_write_tokens"] += cache_write + cache_write_1h
        cost = call_cost(model_id or self.model_id, usage)
        u["model_cost_usd"] += cost
        u["cost_usd"] += cost
        if main_context and usage:
            # What the main agent will carry into its next call: this prompt plus this reply.
            u["context_tokens"] = int(usage.get("input_tokens") or 0) + int(usage.get("output_tokens") or 0)

    def _register_call(self, agent: str, tc: dict[str, Any]) -> list[dict[str, Any]]:
        call = {"id": tc.get("id") or f"call_{uuid.uuid4().hex[:12]}", "name": tc["name"], "args": tc.get("args") or {}}
        self._pending[agent].append(call)
        if call["name"] == "task":
            return [
                {
                    "type": "subagent.started",
                    "agent": agent,
                    "id": call["id"],
                    "subagent_type": call["args"].get("subagent_type") or "general-purpose",
                    "description": call["args"].get("description", ""),
                }
            ]
        return [{"type": "tool.called", "agent": agent, "id": call["id"], "name": call["name"], "args": call["args"]}]

    def _tool_start(self, ns: str, ev: dict[str, Any]) -> list[dict[str, Any]]:
        agent = self.agent_for(ns)
        name = ev.get("name", "")
        raw = ev.get("data", {}).get("input")
        args = raw if isinstance(raw, dict) else {}
        queue = self._pending[agent]
        key = _canon(args)
        idx = next((i for i, c in enumerate(queue) if c["name"] == name and _canon(c["args"]) == key), None)
        if idx is None:
            idx = next((i for i, c in enumerate(queue) if c["name"] == name), None)
        events: list[dict[str, Any]] = []
        if idx is None:  # a tool call we never saw the model make
            events = self._register_call(agent, {"name": name, "args": args})
            idx = len(queue) - 1
        call = queue.pop(idx)
        self._running[ns] = (agent, call["id"], name)
        if name == "task":
            self._subagent_scope[ns] = call["id"]
        return events

    def _tool_end(self, ns: str, out: Any) -> list[dict[str, Any]]:
        info = self._running.pop(ns, None)
        if info is None:
            return []
        agent, call_id, name = info
        msg: ToolMessage | None = None
        update: dict[str, Any] = {}
        if isinstance(out, ToolMessage):
            msg = out
        elif isinstance(out, Command):
            update = out.update if isinstance(out.update, dict) else {}
            msg = next((m for m in update.get("messages") or [] if isinstance(m, ToolMessage)), None)
        text = text_of(msg.content) if msg is not None else text_of(out)
        ok = not (msg is not None and getattr(msg, "status", "success") == "error")

        events: list[dict[str, Any]] = []
        if name == "write_todos" and isinstance(update.get("todos"), list):
            events.append({"type": "todos.updated", "agent": agent, "todos": update["todos"]})
        kind = "subagent.finished" if name == "task" else "tool.result"
        events.append({"type": kind, "agent": agent, "id": call_id, "ok": ok, "output": _truncate(text)})
        return events

    def _tool_error(self, ns: str, error: Any) -> list[dict[str, Any]]:
        if isinstance(error, GraphBubbleUp):
            # Not a failure: the tool paused the run (e.g. ask_question waiting for the merchant).
            # Leave the call open; the resume run reports its result.
            self._running.pop(ns, None)
            return []
        info = self._running.pop(ns, None)
        if info is None:
            return []
        agent, call_id, name = info
        kind = "subagent.finished" if name == "task" else "tool.result"
        return [{"type": kind, "agent": agent, "id": call_id, "ok": False, "output": _truncate(str(error))}]
