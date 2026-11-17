import httpx
import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.agent import catalog
from app.agent.middleware import PROVIDER_KEY, ProviderHistoryMiddleware
from app.agent.models import DeepSeekWithReasoning, make_model
from app.config import get_settings
from tests.conftest import read_events, signup


@pytest.fixture
def settings(monkeypatch):
    s = get_settings()
    catalog.clear_cache()
    yield s
    catalog.clear_cache()


async def test_catalog_without_keys(client):
    await signup(client)
    data = (await client.get("/api/models")).json()
    providers = {p["id"]: p for p in data["providers"]}
    assert set(providers) == {"anthropic", "openai", "google", "deepseek"}
    assert "scripted" not in providers  # offline demo is never offered in the picker
    assert providers["anthropic"]["status"] == "missing_key"
    assert "ANTHROPIC_API_KEY" in providers["anthropic"]["message"]
    assert not any(m["available"] for m in providers["openai"]["models"])
    assert data["default"] == "openai:gpt-6-luna"


async def test_auto_model_resolves_and_is_selectable(settings, monkeypatch):
    monkeypatch.setattr(settings, "openai_api_key", "sk-test")
    monkeypatch.setattr(settings, "model_catalog_verify", False)
    catalog.clear_cache()
    assert await catalog.resolve_model_id("auto") == "openai:gpt-6-luna"
    assert await catalog.check_selectable("auto") is None
    assert catalog.is_auto_model(None) and catalog.normalize_model_id("default") == "auto"


async def test_only_the_selected_provider_is_called(client, settings, monkeypatch):
    await signup(client)
    monkeypatch.setattr(settings, "anthropic_api_key", "sk-good")
    monkeypatch.setattr(settings, "openai_api_key", "sk-bad")
    monkeypatch.setattr(settings, "model_catalog_verify", True)
    called: list[str] = []

    async def fake_list(_client, provider, key):
        called.append(provider)
        if provider == "openai":
            req = httpx.Request("GET", "https://api.openai.com/v1/models")
            raise httpx.HTTPStatusError("nope", request=req, response=httpx.Response(401, request=req))
        return {"claude-sonnet-5-5"}

    monkeypatch.setattr(catalog, "_list_models", fake_list)

    # The model picker calls no provider: a key that's set reads as ready.
    data = (await client.get("/api/models")).json()
    providers = {p["id"]: p for p in data["providers"]}
    assert called == [] and providers["anthropic"]["status"] == "ready" and providers["openai"]["status"] == "ready"

    # Using a Claude model checks Anthropic only, once (cached).
    assert await catalog.check_selectable("anthropic:claude-sonnet-5-5") is None
    assert await catalog.check_selectable("anthropic:claude-opus-5-5") is not None
    assert called == ["anthropic"]

    # The picker then shows what that check found, still without calling anyone.
    data = (await client.get("/api/models")).json()
    providers = {p["id"]: p for p in data["providers"]}
    anthropic = {m["id"]: m for m in providers["anthropic"]["models"]}
    assert anthropic["anthropic:claude-sonnet-5-5"]["available"] is True
    assert anthropic["anthropic:claude-opus-5-5"]["available"] is False
    assert called == ["anthropic"]

    # OpenAI is called only once one of its models is used; then its bad key shows.
    assert "rejected (401)" in (await catalog.check_selectable("openai:gpt-6.1-sol") or "")
    assert called == ["anthropic", "openai"]
    providers = {p["id"]: p for p in (await client.get("/api/models")).json()["providers"]}
    assert providers["openai"]["status"] == "invalid_key"


async def test_send_message_validates_and_remembers_model(client):
    ws = (await signup(client))["workspaces"][0]["id"]
    conv = (await client.post(f"/api/workspaces/{ws}/conversations", json={})).json()["id"]
    url = f"/api/workspaces/{ws}/conversations/{conv}/messages"

    r = await client.post(url, json={"content": "hi", "model": "anthropic:claude-sonnet-5-5"})
    assert r.status_code == 422 and "ANTHROPIC_API_KEY" in r.json()["detail"]
    assert (await client.post(url, json={"content": "hi", "model": "acme:x"})).status_code == 422

    r = await client.post(url, json={"content": "hi", "model": "scripted:demo"})
    assert r.status_code == 202
    assert r.json()["conversation"]["model"] == "scripted:demo"
    events = await read_events(client, r.json()["run"]["id"])
    assert events[-1]["status"] == "completed"
    detail = (await client.get(f"/api/workspaces/{ws}/conversations/{conv}")).json()
    assert detail["model"] == "scripted:demo"
    assert detail["messages"][-1]["meta"]["model"] == "scripted:demo"
    assert (await client.get(f"/api/runs/{r.json()['run']['id']}")).json()["model"] == "scripted:demo"


def test_switching_providers_strips_foreign_reasoning():
    claude = AIMessage(
        content=[{"type": "thinking", "thinking": "hmm", "signature": "sig"}, {"type": "text", "text": "Hello"}],
        tool_calls=[{"name": "ls", "args": {"path": "/"}, "id": "t1"}],
        response_metadata={PROVIDER_KEY: "anthropic"},
    )
    cleaned = ProviderHistoryMiddleware("deepseek")._clean([HumanMessage("hi"), claude])[1]
    assert cleaned.content == "Hello" and cleaned.tool_calls[0]["id"] == "t1"
    kept = ProviderHistoryMiddleware("anthropic")._clean([claude])[0]
    assert kept is claude  # same provider: reasoning blocks preserved


def test_deepseek_sends_reasoning_back():
    model = DeepSeekWithReasoning(model="deepseek-v4-flash", api_key="sk-test")
    msgs = [
        HumanMessage("list files"),
        AIMessage(
            content="",
            additional_kwargs={"reasoning_content": "I should call ls"},
            tool_calls=[{"name": "ls", "args": {"path": "/"}, "id": "t1"}],
        ),
        ToolMessage("a.txt", tool_call_id="t1"),
    ]
    payload = model._get_request_payload(msgs)
    assistant = next(m for m in payload["messages"] if m["role"] == "assistant")
    assert assistant["reasoning_content"] == "I should call ls"


def test_make_model_for_each_provider(settings, monkeypatch):
    for attr in ("anthropic_api_key", "openai_api_key", "gemini_api_key", "deepseek_api_key"):
        monkeypatch.setattr(settings, attr, "sk-test")
    expected = {
        "anthropic:claude-sonnet-5-5": "ChatAnthropic",
        "openai:gpt-6.1-sol": "ChatOpenAI",
        "google:gemini-3.8-flash": "ChatGoogleGenerativeAI",
        "deepseek:deepseek-v4-flash": "DeepSeekWithReasoning",
        "scripted:demo": "ScriptedDemoModel",
    }
    for model_id, cls in expected.items():
        assert type(make_model(model_id)).__name__ == cls
