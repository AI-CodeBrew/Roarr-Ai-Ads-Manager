import pytest

from app.agent.stream import COST_EVENT, MAIN, StreamTranslator
from app.agent.usage import call_cost
from tests.conftest import read_events, signup


def test_call_cost_uses_cache_and_long_context_rates():
    # Sonnet 5.5: $2 in / $10 out / $0.10 cache read / $2.50 5m write / $4 1h write per 1M
    plain = call_cost("anthropic:claude-sonnet-5-5", {"input_tokens": 1_000_000, "output_tokens": 100_000})
    assert plain == pytest.approx(2 + 1)
    cached = call_cost(
        "anthropic:claude-sonnet-5-5",
        {
            "input_tokens": 1_000_000,
            "output_tokens": 0,
            "input_token_details": {"cache_read": 800_000, "cache_creation": 100_000},
        },
    )
    assert cached == pytest.approx(0.1 * 2 + 0.8 * 0.10 + 0.1 * 2.5)
    # GPT-6 Astra: whole request at long-context rates above 272K input tokens
    short = call_cost("openai:gpt-6-astra", {"input_tokens": 100_000, "output_tokens": 10_000})
    long = call_cost("openai:gpt-6-astra", {"input_tokens": 300_000, "output_tokens": 10_000})
    assert short == pytest.approx(0.1 * 10 + 0.01 * 50)
    assert long == pytest.approx(0.3 * 20 + 0.01 * 75)
    assert call_cost("openai:gpt-6-astra", {"input_tokens": 272_000}) == pytest.approx(0.272 * 10)
    # GPT-6 Luna: cache writes at 1.25x input, long-context tier too
    luna = call_cost(
        "openai:gpt-6-luna",
        {"input_tokens": 100_000, "output_tokens": 0, "input_token_details": {"cache_creation": 100_000}},
    )
    assert luna == pytest.approx(0.1 * 0.125)
    assert call_cost("openai:gpt-6-luna", {"input_tokens": 300_000}) == pytest.approx(0.3 * 0.20)
    assert call_cost("scripted:demo", {"input_tokens": 5000, "output_tokens": 5000}) == 0
    assert call_cost("acme:unknown", {"input_tokens": 5000}) == 0


def test_call_cost_reads_anthropic_cache_writes_split_by_ttl():
    # langchain-anthropic zeroes `cache_creation` and reports writes per TTL instead.
    usage = {
        "input_tokens": 11_113,
        "output_tokens": 102,
        "input_token_details": {
            "cache_read": 0,
            "cache_creation": 0,
            "ephemeral_5m_input_tokens": 11_109,
            "ephemeral_1h_input_tokens": 0,
        },
    }
    assert call_cost("anthropic:claude-opus-5-5", usage) == pytest.approx((4 * 4 + 11_109 * 5 + 102 * 20) / 1e6)
    usage["input_token_details"] = {
        "cache_creation": 0,
        "ephemeral_5m_input_tokens": 0,
        "ephemeral_1h_input_tokens": 11_109,
    }
    assert call_cost("anthropic:claude-opus-5-5", usage) == pytest.approx((4 * 4 + 11_109 * 8 + 102 * 20) / 1e6)


def test_deepseek_peak_hours_double_the_price():
    from datetime import UTC, datetime

    usage = {"input_tokens": 1_000_000, "output_tokens": 1_000_000, "input_token_details": {"cache_read": 500_000}}
    off_peak = datetime(2026, 10, 26, 12, tzinfo=UTC)  # Monday 12:00 UTC
    peak = datetime(2026, 10, 26, 7, tzinfo=UTC)  # Monday 07:00 UTC
    weekend = datetime(2026, 10, 25, 7, tzinfo=UTC)  # Sunday 07:00 UTC
    flash_off = 0.5 * 0.15 + 0.5 * 0.003 + 0.60
    assert call_cost("deepseek:deepseek-v4-flash", usage, at=off_peak) == pytest.approx(flash_off)
    assert call_cost("deepseek:deepseek-v4-flash", usage, at=peak) == pytest.approx(2 * flash_off)
    assert call_cost("deepseek:deepseek-v4-flash", usage, at=weekend) == pytest.approx(flash_off)


class _Out:
    def __init__(self, usage):  # type: ignore[no-untyped-def]
        self.usage_metadata, self.tool_calls, self.content = usage, [], ""


def _model_end(ns: str, usage: dict) -> dict:
    return {
        "event": "on_chat_model_end",
        "run_id": ns,
        "data": {"output": _Out(usage)},
        "metadata": {"langgraph_checkpoint_ns": ns, "langgraph_node": "model"},
    }


def test_translator_tracks_cost_and_main_context_only():
    t = StreamTranslator("anthropic:claude-sonnet-5-5")
    ev = t.handle(_model_end("model:1", {"input_tokens": 10_000, "output_tokens": 500}))
    assert ev[-1]["type"] == "usage" and ev[-1]["context_tokens"] == 10_500
    assert ev[-1]["context_window"] == 1_000_000

    # A subagent call adds cost but doesn't change the main agent's context.
    t._subagent_scope["tools:T"] = "call_sub"
    ev = t.handle(_model_end("tools:T|model:2", {"input_tokens": 50_000, "output_tokens": 1000}))
    assert ev[-1]["context_tokens"] == 10_500 and ev[-1]["model_calls"] == 2
    assert ev[-1]["model_cost_usd"] == pytest.approx((60_000 * 2 + 1500 * 10) / 1e6)

    ev = t.handle({"event": "on_custom_event", "name": COST_EVENT, "data": {"usd": 0.005}, "metadata": {}})
    assert ev[0]["tool_cost_usd"] == pytest.approx(0.005)
    assert ev[0]["cost_usd"] == pytest.approx(ev[0]["model_cost_usd"] + 0.005)
    assert MAIN == "main"


async def test_conversation_and_workspace_usage(client):
    ws = (await signup(client))["workspaces"][0]["id"]
    conv = (await client.post(f"/api/workspaces/{ws}/conversations", json={})).json()["id"]
    url = f"/api/workspaces/{ws}/conversations/{conv}/messages"

    detail = (await client.get(f"/api/workspaces/{ws}/conversations/{conv}")).json()
    assert detail["usage"]["cost_usd"] == 0 and detail["usage"]["context_tokens"] == 0

    for text in ("first", "second"):
        run = (await client.post(url, json={"content": text})).json()["run"]["id"]
        events = await read_events(client, run)
        usage_events = [e for e in events if e["type"] == "usage"]
        assert len(usage_events) > 2  # live updates during the run, not just at the end
        assert usage_events[-1]["context_tokens"] == 1280  # scripted model: 1200 in + 80 out

    usage = (await client.get(f"/api/workspaces/{ws}/conversations/{conv}")).json()["usage"]
    assert usage["model_calls"] >= 10 and usage["context_tokens"] == 1280
    assert usage["context_window"] == 200_000 and usage["model"] == "scripted:demo"
    assert usage["cost_usd"] == 0  # the offline demo is free

    totals = (await client.get(f"/api/workspaces/{ws}/usage")).json()
    assert totals["credits_used_total"] == 0 and totals["credits_used_30d"] == 0
    assert "credits_granted" in totals and "credits_remaining" in totals
    assert totals["runs_30d"] == 2 and totals["runs_total"] == 2
    assert [(m["model"], m["runs"]) for m in totals["by_model_30d"]] == [("scripted:demo", 2)]
    assert totals["by_model_30d"][0]["output_tokens"] > 0
    assert totals["by_model_30d"][0]["credits"] == 0


def test_reasoning_summary_parts_get_paragraph_breaks():
    from langchain_core.messages import AIMessageChunk

    from app.agent.stream import StreamTranslator

    t = StreamTranslator("openai:gpt-6-luna")

    def chunk(summary_index: int, text: str) -> list[dict]:
        block = {"type": "reasoning", "index": 0, "summary": [{"index": summary_index, "text": text}]}
        ev = {
            "event": "on_chat_model_stream",
            "run_id": "r1",
            "metadata": {"langgraph_node": "model", "langgraph_checkpoint_ns": ""},
            "data": {"chunk": AIMessageChunk(content=[block])},
        }
        return t.handle(ev)

    texts = []
    for i, piece in [
        (0, ""),
        (0, "**Assessing data**\n\nLooks fine."),
        (1, ""),
        (1, "**Analyzing attribution**"),
        (1, "\n\nMixed."),
    ]:
        texts += [e["text"] for e in chunk(i, piece) if e["type"] == "reasoning.delta"]
    assert "".join(texts) == "**Assessing data**\n\nLooks fine.\n\n**Analyzing attribution**\n\nMixed."


def test_helper_calls_are_priced_at_their_own_model():
    from app.agent.stream import StreamTranslator

    t = StreamTranslator("deepseek:deepseek-v4-flash")
    assert t._model_of({"ls_provider": "openai", "ls_model_name": "gpt-6-luna"}) == "openai:gpt-6-luna"
    assert t._model_of({"ls_provider": "openai", "ls_model_name": "not-in-catalog"}) == "deepseek:deepseek-v4-flash"
    assert t._model_of({}) == "deepseek:deepseek-v4-flash"
