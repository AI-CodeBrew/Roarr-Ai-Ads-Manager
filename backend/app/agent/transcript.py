"""Fold run events into the structured transcript stored on an assistant message.

The frontend runs the same reducer (frontend/src/lib/transcript.ts) on live events,
so a reloaded conversation renders exactly like the live stream did.

Part shapes:
    {"type": "text", "text"}
    {"type": "reasoning", "text"}
    {"type": "tool", "id", "name", "args", "status": running|done|error|cancelled|awaiting_approval, "output"}
    {"type": "subagent", "id", "subagent_type", "description", "status", "output", "parts": [...]}
    {"type": "approval", "approval_id", "action_requests", "review_configs", "status"}
    {"type": "question", "question_id", "questions", "status": pending|answered|skipped|replied, "answers"}
    {"type": "asset", "asset": {id, kind, title, version, file_id, url, content_type, filename}, "created"}
    {"type": "error", "message"}

Assets always go in the top-level parts, even when a helper (subagent) made them: they're
outputs for the merchant, shown as cards that open the asset panel.
"""

from typing import Any

from app.agent.stream import MAIN


class Transcript:
    def __init__(self) -> None:
        self.parts: list[dict[str, Any]] = []
        self.todos: list[dict[str, Any]] | None = None
        self._by_id: dict[str, dict[str, Any]] = {}

    def _container(self, agent: str | None) -> list[dict[str, Any]]:
        if not agent or agent == MAIN:
            return self.parts
        sub = self._by_id.get(agent)
        return sub["parts"] if sub and sub["type"] == "subagent" else self.parts

    def _append_text(self, agent: str | None, kind: str, text: str) -> None:
        container = self._container(agent)
        if container and container[-1]["type"] == kind:
            container[-1]["text"] += text
        else:
            container.append({"type": kind, "text": text})

    def apply(self, ev: dict[str, Any]) -> None:
        t = ev.get("type")
        agent = ev.get("agent")
        if t == "message.delta":
            self._append_text(agent, "text", ev["text"])
        elif t == "reasoning.delta":
            self._append_text(agent, "reasoning", ev["text"])
        elif t == "tool.called":
            part = {
                "type": "tool",
                "id": ev["id"],
                "name": ev["name"],
                "args": ev.get("args") or {},
                "status": "running",
                "output": None,
            }
            self._container(agent).append(part)
            self._by_id[ev["id"]] = part
        elif t == "tool.result":
            if part := self._by_id.get(ev["id"]):
                part["status"] = "done" if ev.get("ok", True) else "error"
                part["output"] = ev.get("output")
        elif t == "subagent.started":
            part = {
                "type": "subagent",
                "id": ev["id"],
                "subagent_type": ev.get("subagent_type"),
                "description": ev.get("description", ""),
                "status": "running",
                "output": None,
                "parts": [],
            }
            self._container(agent).append(part)
            self._by_id[ev["id"]] = part
        elif t == "subagent.finished":
            if part := self._by_id.get(ev["id"]):
                part["status"] = "done" if ev.get("ok", True) else "error"
                part["output"] = ev.get("output")
        elif t == "todos.updated":
            if not agent or agent == MAIN:
                self.todos = ev.get("todos") or []
        elif t == "approval.required":
            names = {a.get("name") for a in ev.get("action_requests") or []}
            for part in self._by_id.values():
                if part["type"] == "tool" and part["status"] == "running" and part["name"] in names:
                    part["status"] = "awaiting_approval"
            self.parts.append(
                {
                    "type": "approval",
                    "approval_id": ev["approval_id"],
                    "action_requests": ev.get("action_requests") or [],
                    "review_configs": ev.get("review_configs") or [],
                    "status": "pending",
                }
            )
        elif t == "question.required":
            for part in self._by_id.values():
                if part["type"] == "tool" and part["status"] == "running" and part["name"] == "ask_question":
                    part["status"] = "awaiting_answer"
            self.parts.append(
                {
                    "type": "question",
                    "question_id": ev["question_id"],
                    "questions": ev.get("questions") or [],
                    "status": "pending",
                    "answers": None,
                }
            )
        elif t in ("asset.created", "asset.updated"):
            self.parts.append({"type": "asset", "asset": ev.get("asset") or {}, "created": t == "asset.created"})
        elif t == "error":
            self.parts.append({"type": "error", "message": ev.get("message", "Something went wrong")})

    def finalize(self, status: str) -> None:
        """Close anything still marked running when the run ends."""
        end = "cancelled" if status in ("cancelled", "failed") else None
        for part in self._by_id.values():
            if part["status"] == "running" and (end or status == "completed"):
                part["status"] = end or "done"

    def text(self) -> str:
        return "".join(p["text"] for p in self.parts if p["type"] == "text")
