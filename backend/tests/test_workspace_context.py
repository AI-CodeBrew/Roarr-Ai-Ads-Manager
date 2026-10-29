from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, SystemMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import tool

from app.agent.factory import build_agent
from app.agent.workspace_context import WorkspaceContextMiddleware, append_to_system, format_connections
from app.runtime import get_runtime
from app.tools import requires_connector
from tests.conftest import read_events, signup

SHOPIFY_TOKEN = "shpat_0123456789abcdef0123456789abcdef"

CONNECTIONS = [
    {
        "provider": "shopify",
        "name": "Shopify",
        "description": "Store, products and orders.",
        "connected": True,
        "details": {"shop_domain": "my-store.myshopify.com"},
    },
    {"provider": "meta", "name": "Meta", "description": "Facebook & Instagram ads.", "connected": False, "details": {}},
]


def test_format_connections():
    text = format_connections(CONNECTIONS)
    assert "- Shopify (Store, products and orders): connected, store my-store.myshopify.com" in text
    assert "- Meta (Facebook & Instagram ads): not connected" in text
    assert "source of truth" in text


def test_system_prompt_append_keeps_existing_blocks():
    assert append_to_system(None, "X").content == "X"
    assert append_to_system(SystemMessage(content="base"), "X").content == "base\n\nX"
    blocks = append_to_system(SystemMessage(content=[{"type": "text", "text": "base"}]), "X").content
    assert blocks[-1] == {"type": "text", "text": "X"} and blocks[0]["text"] == "base"


@requires_connector("shopify")
@tool
def list_products() -> str:
    """List products."""
    return ""


@requires_connector("meta")
@tool
def get_ad_spend() -> str:
    """Ad spend."""
    return ""


@tool
def calculator() -> str:
    """Math."""
    return ""


class _Req:
    """Minimal stand-in for ModelRequest.override."""

    def __init__(self, tools: list[Any]) -> None:
        self.tools, self.system_message = tools, SystemMessage(content="base")

    def override(self, **kw: Any) -> dict[str, Any]:
        return kw


def test_tools_for_unconnected_providers_are_hidden():
    out = WorkspaceContextMiddleware()._apply(_Req([list_products, get_ad_spend, calculator]), CONNECTIONS)  # type: ignore[arg-type]
    assert [t.name for t in out["tools"]] == ["list_products", "calculator"]
    assert "Meta (Facebook & Instagram ads): not connected" in out["system_message"].content


PROMPTS: list[tuple[str, str]] = []


class CaptureModel(BaseChatModel):
    """Main agent: delegates once to a subagent, then answers. Records every system prompt."""

    @property
    def _llm_type(self) -> str:
        return "capture"

    def bind_tools(self, tools, **kw):  # type: ignore[no-untyped-def]
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kw):  # type: ignore[no-untyped-def]
        system = messages[0].content if messages and messages[0].type == "system" else ""
        system = system if isinstance(system, str) else " ".join(b.get("text", "") for b in system)
        humans = [m for m in messages if m.type == "human"]
        is_sub = bool(humans) and str(humans[0].content).startswith("SUBTASK")
        PROMPTS.append(("sub" if is_sub else "main", system))
        if is_sub:
            msg = AIMessage(content="sub done")
        elif not any(m.type == "tool" for m in messages[messages.index(humans[-1]) :]):
            msg = AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "task",
                        "id": "c1",
                        "args": {"subagent_type": "general-purpose", "description": "SUBTASK check the store"},
                    }
                ],
            )
        else:
            msg = AIMessage(content="All done.")
        return ChatResult(generations=[ChatGeneration(message=msg)])


async def test_agent_and_subagent_see_live_connection_status(client):
    rt = get_runtime()
    rt.agents.override = build_agent(checkpointer=rt.checkpointer, store=rt.store, model=CaptureModel())
    PROMPTS.clear()
    try:
        ws = (await signup(client))["workspaces"][0]["id"]
        await client.put(
            f"/api/workspaces/{ws}/connectors/shopify",
            json={"shop_domain": "my-store.myshopify.com", "access_token": SHOPIFY_TOKEN},
        )
        conv = (await client.post(f"/api/workspaces/{ws}/conversations", json={})).json()["id"]
        url = f"/api/workspaces/{ws}/conversations/{conv}/messages"

        run = (await client.post(url, json={"content": "what can you see?"})).json()["run"]["id"]
        assert (await read_events(client, run))[-1]["status"] == "completed"
        main = [p for who, p in PROMPTS if who == "main"]
        sub = [p for who, p in PROMPTS if who == "sub"]
        assert main and sub
        for prompt in (main[0], sub[0]):
            assert "Shopify (Store, products and orders): connected, store my-store.myshopify.com" in prompt
            assert "Meta (Facebook & Instagram ads): not connected" in prompt
            assert SHOPIFY_TOKEN not in prompt
        # After the stable instructions (cacheable prefix); only workspace memory follows it.
        block = main[0].index("## Connected accounts")
        assert main[0].index("You are Kluck") < main[0].index("write_todos") < block

        # Disconnect mid-conversation: the next turn sees it immediately.
        await client.delete(f"/api/workspaces/{ws}/connectors/shopify")
        PROMPTS.clear()
        run = (await client.post(url, json={"content": "and now?"})).json()["run"]["id"]
        assert (await read_events(client, run))[-1]["status"] == "completed"
        latest = [p for who, p in PROMPTS if who == "main"][0]
        assert "Shopify (Store, products and orders): not connected" in latest
    finally:
        rt.agents.override = None
