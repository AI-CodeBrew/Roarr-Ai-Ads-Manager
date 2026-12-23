"""Which chat models the merchant can pick.

A curated list per provider (edit PROVIDERS to add or retire models; each model carries
its context window and list price, used for the cost estimate). A provider is
selectable when its API key is set. When verification is on, the backend asks each
provider for its model list (cached) and marks models the key can't use, so the
picker never offers a model that will fail, and a rejected key is shown as such.
"""

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Any, Literal

import httpx

from app.config import Settings, get_settings

log = logging.getLogger(__name__)

ProviderStatus = Literal["ready", "missing_key", "invalid_key", "unverified"]


@dataclass(frozen=True)
class Price:
    """USD per 1M tokens. Published list prices; used to estimate cost, not to bill."""

    input: float
    output: float
    cache_read: float | None = None  # None: same as input
    cache_write: float | None = None  # None: same as input
    cache_write_1h: float | None = None  # Anthropic 1-hour cache writes; None: same as cache_write
    long_above: int | None = None  # prompts with more than this many input tokens use `long`
    long: "Price | None" = None
    peak: "Price | None" = None  # DeepSeek: used during its peak hours (see usage.is_deepseek_peak)


FREE = Price(0, 0)


@dataclass(frozen=True)
class ModelSpec:
    id: str  # "provider:model"
    name: str
    note: str = ""
    context_window: int = 200_000
    price: Price = FREE
    vision: bool = True  # accepts images in messages (the agent can look at its renders)


@dataclass(frozen=True)
class ProviderSpec:
    id: str
    name: str
    env_var: str | None  # None = needs no key
    settings_key: str | None
    default: str
    models: tuple[ModelSpec, ...]


# Order: cheapest day-to-day providers first. Scripted stays registered for offline
# tests only and is never returned by `catalog()` (not offered in the picker).
PROVIDERS: tuple[ProviderSpec, ...] = (
    ProviderSpec(
        id="openai",
        name="OpenAI",
        env_var="OPENAI_API_KEY",
        settings_key="openai_api_key",
        default="openai:gpt-6-luna",
        models=(
            ModelSpec(
                "openai:gpt-6-luna",
                "GPT-6 Luna",
                "Cheapest — default for chat",
                context_window=1_050_000,
                price=Price(
                    0.10,
                    0.50,
                    cache_read=0.01,
                    cache_write=0.125,
                    long_above=272_000,
                    long=Price(0.20, 0.75, cache_read=0.02, cache_write=0.25),
                ),
            ),
            ModelSpec(
                "openai:gpt-6.1-sol",
                "GPT-6.1 Sol",
                "Stronger reasoning",
                context_window=1_050_000,
                price=Price(
                    2,
                    10,
                    cache_read=0.10,
                    cache_write=2.5,
                    long_above=272_000,
                    long=Price(4, 15, cache_read=0.20, cache_write=5),
                ),
            ),
            ModelSpec(
                "openai:gpt-6-sol",
                "GPT-6 Sol",
                "Flagship",
                context_window=1_050_000,
                price=Price(
                    2,
                    10,
                    cache_read=0.20,
                    cache_write=2.5,
                    long_above=272_000,
                    long=Price(4, 15, cache_read=0.40, cache_write=5),
                ),
            ),
            ModelSpec(
                "openai:gpt-6-astra",
                "GPT-6 Astra",
                "Most expensive",
                context_window=1_000_000,
                price=Price(
                    10,
                    50,
                    cache_read=1.0,
                    cache_write=12.5,
                    long_above=272_000,
                    long=Price(20, 75, cache_read=2.0, cache_write=25),
                ),
            ),
        ),
    ),
    ProviderSpec(
        id="google",
        name="Google Gemini",
        env_var="GEMINI_API_KEY",
        settings_key="gemini_api_key",
        default="google:gemini-3.8-flash",
        models=(
            ModelSpec(
                "google:gemini-3.8-flash",
                "Gemini 3.8 Flash",
                "Fast chat · videos use Omni",
                context_window=1_000_000,
                price=Price(0.75, 3.75, cache_read=0.075),
            ),
        ),
    ),
    ProviderSpec(
        id="anthropic",
        name="Anthropic",
        env_var="ANTHROPIC_API_KEY",
        settings_key="anthropic_api_key",
        default="anthropic:claude-sonnet-5-5",
        models=(
            ModelSpec(
                "anthropic:claude-sonnet-5-5",
                "Claude Sonnet 5.5",
                "Balanced (needs Anthropic key)",
                context_window=1_000_000,
                price=Price(2, 10, cache_read=0.10, cache_write=2.5, cache_write_1h=4),
            ),
            ModelSpec(
                "anthropic:claude-opus-5-5",
                "Claude Opus 5.5",
                "Most capable — costly",
                context_window=1_000_000,
                price=Price(4, 20, cache_read=0.20, cache_write=5, cache_write_1h=8),
            ),
        ),
    ),
    ProviderSpec(
        id="deepseek",
        name="DeepSeek",
        env_var="DEEPSEEK_API_KEY",
        settings_key="deepseek_api_key",
        default="deepseek:deepseek-v4-flash",
        models=(
            ModelSpec(
                "deepseek:deepseek-v4-flash",
                "DeepSeek V4 Flash",
                "Cheap text (no vision)",
                context_window=1_048_576,
                price=Price(0.15, 0.60, cache_read=0.003, peak=Price(0.30, 1.20, cache_read=0.006)),
                vision=False,
            ),
            ModelSpec(
                "deepseek:deepseek-v4-pro",
                "DeepSeek V4 Pro",
                "Stronger text (no vision)",
                context_window=1_048_576,
                price=Price(0.66, 1.98, cache_read=0.022, peak=Price(1.32, 3.96, cache_read=0.044)),
                vision=False,
            ),
        ),
    ),
    # Kept for unit/integration tests only — never listed in the merchant model picker.
    ProviderSpec(
        id="scripted",
        name="Offline demo",
        env_var=None,
        settings_key=None,
        default="scripted:demo",
        models=(ModelSpec("scripted:demo", "Scripted demo", "Tests only", context_window=200_000, vision=False),),
    ),
)

BY_PROVIDER = {p.id: p for p in PROVIDERS}
BY_MODEL = {m.id: (p, m) for p in PROVIDERS for m in p.models}


AUTO_MODEL = "auto"


def is_auto_model(model_id: str | None) -> bool:
    return not model_id or model_id.strip().lower() in ("auto", "default")


def normalize_model_id(model_id: str) -> str:
    """Accept legacy values ("scripted") and bare names. `auto` stays `auto` until resolved."""
    if is_auto_model(model_id):
        return AUTO_MODEL
    if model_id == "scripted":
        return "scripted:demo"
    return model_id


def provider_of(model_id: str) -> str:
    mid = normalize_model_id(model_id)
    if mid == AUTO_MODEL:
        return AUTO_MODEL
    return mid.split(":", 1)[0]


def api_key(provider: ProviderSpec, settings: Settings | None = None) -> str | None:
    if provider.settings_key is None:
        return None
    value = getattr(settings or get_settings(), provider.settings_key)
    return value.strip() if isinstance(value, str) and value.strip() else None


# ---- verification against provider model lists -------------------------------------

_CACHE_TTL = 600.0
_cache: dict[str, tuple[float, ProviderStatus, set[str] | None, str]] = {}
_lock = asyncio.Lock()


async def _list_models(client: httpx.AsyncClient, provider: str, key: str) -> set[str]:
    if provider == "anthropic":
        r = await client.get(
            "https://api.anthropic.com/v1/models",
            params={"limit": 1000},
            headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
        )
        r.raise_for_status()
        return {m["id"] for m in r.json().get("data", [])}
    if provider == "openai":
        r = await client.get("https://api.openai.com/v1/models", headers={"Authorization": f"Bearer {key}"})
        r.raise_for_status()
        return {m["id"] for m in r.json().get("data", [])}
    if provider == "google":
        r = await client.get(
            "https://generativelanguage.googleapis.com/v1beta/models",
            params={"pageSize": 1000},
            headers={"x-goog-api-key": key},
        )
        r.raise_for_status()
        return {m["name"].removeprefix("models/") for m in r.json().get("models", [])}
    if provider == "deepseek":
        r = await client.get("https://api.deepseek.com/models", headers={"Authorization": f"Bearer {key}"})
        r.raise_for_status()
        return {m["id"] for m in r.json().get("data", [])}
    raise ValueError(provider)


async def _verify(provider: ProviderSpec, key: str) -> tuple[ProviderStatus, set[str] | None, str]:
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            return "ready", await _list_models(client, provider.id, key), ""
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        if code in (401, 403):
            return "invalid_key", None, f"{provider.env_var} was rejected ({code}). Check the key in .env."
        return "unverified", None, f"Couldn't check models ({code})."
    except httpx.HTTPError as exc:
        log.warning("model list for %s failed: %s", provider.id, exc)
        return "unverified", None, "Couldn't reach the provider to check models."


async def provider_status(
    provider: ProviderSpec, settings: Settings | None = None, *, check: bool = True
) -> tuple[ProviderStatus, set[str] | None, str]:
    """A provider's key status. `check=False` never contacts the provider: it reports what an earlier
    check found, or "ready" when a key is set. Only a provider about to be used is checked, so a
    provider nobody picked is never called."""
    s = settings or get_settings()
    if provider.env_var is None:
        return "ready", None, ""
    key = api_key(provider, s)
    if not key:
        return "missing_key", None, f"Add {provider.env_var} to .env to use {provider.name}."
    if not s.model_catalog_verify:
        return "ready", None, ""
    cache_key = f"{provider.id}:{hash(key)}"
    hit = _cache.get(cache_key)
    if hit and (not check or time.monotonic() - hit[0] < _CACHE_TTL):
        return hit[1], hit[2], hit[3]
    if not check:
        return "ready", None, ""
    async with _lock:
        status, ids, message = await _verify(provider, key)
        _cache[cache_key] = (time.monotonic(), status, ids, message)
    return status, ids, message


def clear_cache() -> None:
    _cache.clear()


async def catalog(settings: Settings | None = None) -> dict[str, Any]:
    """The model picker's list. Makes no provider calls: availability comes from which keys are set
    and what checking the models actually used found (`check_selectable`)."""
    s = settings or get_settings()
    # Never offer the offline scripted demo in the product UI.
    public = [p for p in PROVIDERS if p.id != "scripted"]
    results = await asyncio.gather(*(provider_status(p, s, check=False) for p in public))
    providers = []
    for p, (status, ids, message) in zip(public, results, strict=True):
        models = []
        for m in p.models:
            name = m.id.split(":", 1)[1]
            listed = ids is None or name in ids
            available = status in ("ready", "unverified") and listed
            models.append(
                {
                    "id": m.id,
                    "name": m.name,
                    "note": m.note,
                    "available": available,
                    "context_window": m.context_window,
                    "price": {"input": m.price.input, "output": m.price.output},
                    "unavailable_reason": None if available or status != "ready" else "Not available for this API key",
                }
            )
        providers.append(
            {
                "id": p.id,
                "name": p.name,
                "status": status,
                "env_var": p.env_var,
                "message": message,
                "default": p.default,
                "models": models,
            }
        )
    return {"default": _default_model(s, providers), "providers": providers}


def _default_model(s: Settings, providers: list[dict[str, Any]]) -> str:
    """Prefer MODEL when usable; otherwise the cheapest available chat model."""
    available = [m["id"] for p in providers for m in p["models"] if m["available"]]
    wanted = normalize_model_id(s.model)
    if wanted in available:
        return wanted
    priced: list[tuple[float, str]] = []
    for mid in available:
        spec = spec_for(mid)
        if spec is None:
            continue
        priced.append((spec.price.input + spec.price.output, mid))
    if priced:
        priced.sort()
        return priced[0][1]
    if wanted and provider_of(wanted) != "scripted":
        return wanted
    return "openai:gpt-6-luna"


async def check_selectable(model_id: str, settings: Settings | None = None) -> str | None:
    """Return an error message if the model can't be used right now, else None. Checks this model's
    provider only (its key and model list, cached for 10 minutes)."""
    model_id = normalize_model_id(model_id)
    if model_id == AUTO_MODEL:
        resolved = await resolve_default(settings)
        if is_auto_model(resolved) or resolved not in BY_MODEL:
            return "No model provider is configured. Add OPENAI_API_KEY or GEMINI_API_KEY."
        return await check_selectable(resolved, settings)
    if model_id not in BY_MODEL:
        return f"Unknown model '{model_id}'"
    provider, _ = BY_MODEL[model_id]
    status, ids, message = await provider_status(provider, settings)
    if status in ("missing_key", "invalid_key"):
        return message
    if ids is not None and model_id.split(":", 1)[1] not in ids:
        return f"{model_id} isn't available for this {provider.name} API key"
    return None


async def resolve_default(settings: Settings | None = None) -> str:
    """The model `auto` runs: the picker's default, except that with MODEL=scripted:demo (tests, the
    offline demo) and no real provider available it runs the scripted model, which the picker never
    lists."""
    s = settings or get_settings()
    listing = await catalog(s)
    wanted = normalize_model_id(s.model)
    if provider_of(wanted) == "scripted" and not any(m["available"] for p in listing["providers"] for m in p["models"]):
        return wanted
    return listing["default"]


async def resolve_model_id(model_id: str | None, settings: Settings | None = None) -> str:
    """Turn `auto` / empty into the cheapest available chat model; otherwise normalize."""
    if is_auto_model(model_id):
        return await resolve_default(settings)
    return normalize_model_id(model_id or "")


def supports_vision(model_id: str | None) -> bool:
    spec = spec_for(model_id)
    return bool(spec and spec.vision)


def spec_for(model_id: str | None) -> ModelSpec | None:
    if not model_id:
        return None
    hit = BY_MODEL.get(normalize_model_id(model_id))
    return hit[1] if hit else None
