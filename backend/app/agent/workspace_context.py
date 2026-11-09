"""Tell the agent which accounts the workspace has connected (and which assets this chat has),
and only offer tools that can work.

Runs on the main agent and on every subagent. The status is read from the database at
the start of each run (and at most every few seconds within a long run), then appended
after the stable instructions (base prompt, file/subagent/planning tools) so that large
prefix stays prompt-cached; only the workspace memory section comes after it.

It is rebuilt on every model call rather than stored in the conversation, so it can
never go stale: connecting Shopify mid-chat shows up on the next turn.

Tools declare the connector they need with `@requires_connector("shopify")` (app/tools);
they are hidden from the model while that connector isn't connected.
"""

import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse
from langchain_core.messages import SystemMessage
from sqlalchemy import select

from app.db.models import Asset
from app.db.session import SessionLocal
from app.services.connectors import connection_summary

REFRESH_SECONDS = 5.0
# What Kluck knows about the store (economics, brand, customers, …), built by the strategy skills.
# Loaded into the main agent's prompt by the memory middleware; skipped while it doesn't exist.
STORE_PROFILE = "/memories/store-profile.md"
_DETAIL_LABELS = {"shop_domain": "store", "ad_account_id": "ad account"}


def format_connections(connections: list[dict[str, Any]]) -> str:
    lines = [
        "## Connected accounts",
        "Checked at the start of every turn. This is the source of truth: if anything earlier in the "
        "conversation disagrees, trust this list.",
    ]
    for c in connections:
        if c["connected"]:
            details = ", ".join(f"{_DETAIL_LABELS.get(k, k)} {v}" for k, v in c["details"].items())
            lines.append(
                f"- {c['name']} ({c['description'].rstrip('.')}): connected" + (f", {details}" if details else "")
            )
            for w in c.get("warnings") or []:
                lines.append(f"  - Limitation: {w}")
        elif c.get("needs_reconnect"):
            lines.append(
                f"- {c['name']} ({c['description'].rstrip('.')}): needs reconnecting. Its token was rejected "
                "(expired, revoked or the password changed), so its data and changes are unavailable. If the "
                "merchant asks for anything that needs it, tell them to paste a new token on the Connectors page "
                "(Settings → Connectors)."
            )
        else:
            lines.append(f"- {c['name']} ({c['description'].rstrip('.')}): not connected")
    if any(c["connected"] for c in connections):
        lines.append(
            "Read connected accounts' data with Python in your sandbox (`from kluck import shopify, meta`; "
            "skills: shopify-data, meta-ads-data). Change them only with `shopify_write` / `meta_write`."
        )
    lines.append(
        '"Connected" means the merchant saved credentials on the Connectors page; if a credential stops '
        "working, calls report an auth error and the merchant needs to update it there. To connect an "
        "account, the merchant opens Settings → Connectors (bottom of the left sidebar). You never see "
        "credentials, so never ask the merchant to paste tokens or passwords into the chat."
    )
    return "\n".join(lines)


def format_assets(assets: list[dict[str, Any]]) -> str:
    if not assets:
        return ""
    lines = [
        "## Assets in this chat",
        "What you've made for the merchant so far; they see these in the asset panel. Refer to them by "
        "title. To change one, use its asset id: `update_document` for documents, `generate_image` with "
        "`asset_id` for images.",
    ]
    for a in assets:
        version = f", version {a['version']}" if a["version"] > 1 else ""
        lines.append(f'- {a["kind"].capitalize()} "{a["title"]}" (asset id {a["id"]}{version})')
    return "\n".join(lines)


def format_profile_status(state: Any) -> str:
    """Say whether the store profile exists, so the agent never tries to read a missing file.

    The memory middleware silently skips missing files, and only the main agent has it: helpers
    (subagents) have no `memory_contents` in their state."""
    memory = state.get("memory_contents") if isinstance(state, dict) or hasattr(state, "get") else None
    if memory is None:
        return (
            "## Store profile\n"
            f"You're a helper: work from your brief. The store profile ({STORE_PROFILE}) may not exist "
            "yet; read it only if the brief lacks something essential, and never write it."
        )
    if memory.get(STORE_PROFILE, "").strip():
        return (
            "## Store profile\n"
            f"Already loaded above in <agent_memory> from {STORE_PROFILE}: don't read it again. "
            "Update a section with `edit_file`."
        )
    return (
        "## Store profile\n"
        f"Not built yet: {STORE_PROFILE} doesn't exist, so don't try to read it. The strategy skills "
        "create it: start it with `write_file` from /skills/onboarding/profile-template.md, filling only "
        "the sections you have. Once you've created it in this conversation, change it with `edit_file`."
    )


def append_to_system(message: SystemMessage | None, text: str) -> SystemMessage:
    if message is None:
        return SystemMessage(content=text)
    content = message.content
    if isinstance(content, str):
        return SystemMessage(content=f"{content}\n\n{text}" if content else text)
    return SystemMessage(content=[*content, {"type": "text", "text": text}])


def required_connector(tool: Any) -> str | None:
    metadata = getattr(tool, "metadata", None) or {}
    return metadata.get("requires_connector")


class WorkspaceContextMiddleware(AgentMiddleware):
    def __init__(self) -> None:
        super().__init__()
        self._cache: dict[str, tuple[float, list[dict[str, Any]], list[dict[str, Any]]]] = {}

    async def _load(self, ctx: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        hit = self._cache.get(ctx.run_id)
        if hit and time.monotonic() - hit[0] < REFRESH_SECONDS:
            return hit[1], hit[2]
        async with SessionLocal() as db:
            connections = await connection_summary(db, uuid.UUID(ctx.workspace_id))
            rows = await db.execute(
                select(Asset.id, Asset.kind, Asset.title, Asset.current_version)
                .where(Asset.conversation_id == uuid.UUID(ctx.conversation_id))
                .order_by(Asset.created_at)
                .limit(100)
            )
            assets = [{"id": str(r[0]), "kind": r[1], "title": r[2], "version": r[3]} for r in rows]
        if len(self._cache) > 500:
            self._cache.clear()
        self._cache[ctx.run_id] = (time.monotonic(), connections, assets)
        return connections, assets

    def _apply(
        self, request: ModelRequest, connections: list[dict[str, Any]], assets: list[dict[str, Any]] | None = None
    ) -> ModelRequest:
        connected = {c["provider"] for c in connections if c["connected"]}
        tools = [t for t in request.tools if (req := required_connector(t)) is None or req in connected]
        parts = (
            format_connections(connections),
            format_profile_status(getattr(request, "state", None)),
            format_assets(assets or []),
        )
        text = "\n\n".join(x for x in parts if x)
        return request.override(system_message=append_to_system(request.system_message, text), tools=tools)

    async def awrap_model_call(
        self, request: ModelRequest, handler: Callable[[ModelRequest], Awaitable[ModelResponse]]
    ) -> Any:
        ctx = request.runtime.context
        if ctx is None:  # no workspace (e.g. a bare graph in tests)
            return await handler(request)
        connections, assets = await self._load(ctx)
        return await handler(self._apply(request, connections, assets))
