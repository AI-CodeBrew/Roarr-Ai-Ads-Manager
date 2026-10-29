"""Token usage → estimated cost, and context-window tracking."""

import logging
from datetime import UTC, datetime
from typing import Any

from app.agent.catalog import FREE, Price, provider_of, spec_for

log = logging.getLogger(__name__)

# DeepSeek peak hours (UTC, Monday-Friday). Chinese public holidays are off-peak but not modelled.
DEEPSEEK_PEAK_HOURS = ((1, 4), (6, 10))

_unpriced: set[str] = set()


def _rate(value: float | None, fallback: float) -> float:
    return fallback if value is None else value


def is_deepseek_peak(at: datetime) -> bool:
    at = at.astimezone(UTC)
    return at.weekday() < 5 and any(start <= at.hour < end for start, end in DEEPSEEK_PEAK_HOURS)


def cache_tokens(details: dict[str, Any]) -> tuple[int, int, int]:
    """(cache read, 5-minute/default cache write, 1-hour cache write) from `input_token_details`.

    langchain-anthropic reports writes split by TTL and zeroes the generic `cache_creation`
    when it does, so the generic and per-TTL counts never overlap.
    """
    read = int(details.get("cache_read") or 0)
    write = int(details.get("cache_creation") or 0) + int(details.get("ephemeral_5m_input_tokens") or 0)
    write_1h = int(details.get("ephemeral_1h_input_tokens") or 0)
    return read, write, write_1h


def call_cost(model_id: str | None, usage: dict[str, Any] | None, at: datetime | None = None) -> float:
    """Estimated USD for one model call from LangChain `usage_metadata`.

    `input_tokens` is the whole prompt; cached reads/writes are part of it and priced separately.
    """
    if not usage:
        return 0.0
    spec = spec_for(model_id)
    if spec is None and model_id and provider_of(model_id) != "scripted" and model_id not in _unpriced:
        _unpriced.add(model_id)
        log.warning("no price for model %s; its cost is counted as $0", model_id)
    price: Price = spec.price if spec else FREE
    if price.peak and is_deepseek_peak(at or datetime.now(UTC)):
        price = price.peak
    total_in = int(usage.get("input_tokens") or 0)
    if price.long and price.long_above and total_in > price.long_above:
        price = price.long
    cache_read, cache_write, cache_write_1h = cache_tokens(usage.get("input_token_details") or {})
    uncached = max(total_in - cache_read - cache_write - cache_write_1h, 0)
    out = int(usage.get("output_tokens") or 0)
    write_rate = _rate(price.cache_write, price.input)
    usd = (
        uncached * price.input
        + cache_read * _rate(price.cache_read, price.input)
        + cache_write * write_rate
        + cache_write_1h * _rate(price.cache_write_1h, write_rate)
        + out * price.output
    )
    return usd / 1_000_000


def empty_usage(model_id: str | None) -> dict[str, Any]:
    spec = spec_for(model_id)
    return {
        "model": model_id,
        "input_tokens": 0,
        "output_tokens": 0,
        "cache_read_tokens": 0,
        "cache_write_tokens": 0,
        "model_calls": 0,
        "model_cost_usd": 0.0,
        "tool_cost_usd": 0.0,
        "cost_usd": 0.0,
        "context_tokens": 0,  # size of the main agent's last prompt + reply
        "context_window": spec.context_window if spec else None,
    }
