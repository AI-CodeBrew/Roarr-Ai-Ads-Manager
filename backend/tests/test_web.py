from typing import Any

import pytest

from app.agent.factory import build_agent
from app.config import get_settings
from app.integrations import exa
from app.integrations.errors import PlatformError
from app.runtime import get_runtime
from app.tools import read_tools
from app.tools.web import UNTRUSTED_NOTE, web_fetch, web_search
from tests.conftest import read_events, signup
from tests.test_sandbox import SCRIPT, ExecModel

RESULTS = {
    "results": [
        {
            "title": "Advantage+ updates",
            "url": "https://example.com/a",
            "publishedDate": "2026-10-02T10:00:00.000Z",
            "highlights": ["Meta merged   Advantage+ shopping into\nsales campaigns.", "Budgets now…"],
        },
        {"title": None, "url": "https://example.com/b", "text": "Fallback text " * 100},
    ]
}


@pytest.fixture
def exa_key(monkeypatch):
    monkeypatch.setattr(get_settings(), "exa_api_key", "exa-test")


async def test_web_search_formats_and_wraps(exa_key, monkeypatch):
    seen: dict[str, Any] = {}

    async def fake_search(key, **kw):
        seen.update(kw, key=key)
        return RESULTS

    monkeypatch.setattr(exa, "search", fake_search)
    out = await web_search.ainvoke(
        {
            "query": "advantage plus changes",
            "num_results": 50,
            "start_published_date": "2026-09-01",
            "include_domains": ["meta.com"],
        }
    )
    assert out.startswith('<external_content source="web_search"') and UNTRUSTED_NOTE in out
    assert "[1] Advantage+ updates" in out and "https://example.com/a  (published 2026-10-02)" in out
    assert "> Meta merged Advantage+ shopping into sales campaigns." in out  # whitespace collapsed
    assert "[2] https://example.com/b" in out and "Fallback text" in out
    assert seen["key"] == "exa-test" and seen["num_results"] == 10  # capped
    assert seen["start_published_date"] == "2026-09-01T00:00:00.000Z" and seen["include_domains"] == ["meta.com"]

    assert "must look like" in await web_search.ainvoke({"query": "x", "start_published_date": "Sept 1"})


async def test_web_search_errors_are_readable(exa_key, monkeypatch):
    async def boom(key, **kw):
        raise PlatformError("auth_failed", "Exa rejected EXA_API_KEY. Check the key in .env.", 401)

    monkeypatch.setattr(exa, "search", boom)
    assert "Exa rejected EXA_API_KEY" in await web_search.ainvoke({"query": "x"})


async def test_web_fetch(exa_key, monkeypatch):
    async def fake_contents(key, *, urls, max_characters):
        assert urls == ["https://example.com/a"] and max_characters == 1000
        return {
            "results": [{"title": "Page A", "url": urls[0], "text": "Body " * 1000}],
            "statuses": [{"id": "https://bad.example", "status": "error", "error": {"tag": "CRAWL_NOT_FOUND"}}],
        }

    monkeypatch.setattr(exa, "contents", fake_contents)
    out = await web_fetch.ainvoke({"urls": ["https://example.com/a", "javascript:alert(1)"], "max_characters": 10})
    assert "## Page A" in out and "CRAWL_NOT_FOUND" in out and out.endswith("</external_content>")
    assert len(out) < 1500  # respects the per-page limit


def test_web_tools_only_with_key(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "exa_api_key", None)
    names = [t.name for t in read_tools()]
    assert "web_search" not in names and "web_fetch" not in names
    monkeypatch.setattr(s, "exa_api_key", "exa-test")
    names = [t.name for t in read_tools()]
    assert "web_search" in names and "web_fetch" in names


async def test_agent_and_subagents_get_web_tools(client, exa_key, monkeypatch):
    async def fake_search(key, **kw):
        return RESULTS

    monkeypatch.setattr(exa, "search", fake_search)
    rt = get_runtime()
    rt.agents.override = build_agent(
        checkpointer=rt.checkpointer, store=rt.store, model=ExecModel(), sandbox=rt.agents.sandbox
    )
    SCRIPT.clear()
    try:
        ws = (await signup(client))["workspaces"][0]["id"]
        conv = (await client.post(f"/api/workspaces/{ws}/conversations", json={})).json()["id"]
        url = f"/api/workspaces/{ws}/conversations/{conv}/messages"

        SCRIPT["call"] = {"name": "web_search", "args": {"query": "skincare trends 2026"}}
        run = (await client.post(url, json={"content": "research"})).json()["run"]["id"]
        events = await read_events(client, run)
        assert events[-1]["status"] == "completed"
        assert "Advantage+ updates" in next(e for e in events if e["type"] == "tool.result")["output"]
        assert {"web_search", "web_fetch"} <= set(SCRIPT["bound"][0])

        SCRIPT["call"] = {"name": "task", "args": {"subagent_type": "general-purpose", "description": "SUB: research"}}
        run = (await client.post(url, json={"content": "delegate"})).json()["run"]["id"]
        assert (await read_events(client, run))[-1]["status"] == "completed"
        assert {"web_search", "web_fetch"} <= set(SCRIPT["sub_bound"][0])
    finally:
        rt.agents.override = None
