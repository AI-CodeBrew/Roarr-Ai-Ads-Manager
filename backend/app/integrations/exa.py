"""Exa web search API (https://exa.ai)."""

from typing import Any

import httpx

from app.integrations.errors import PlatformError

BASE_URL = "https://api.exa.ai"


async def _post(api_key: str, path: str, body: dict[str, Any]) -> dict[str, Any]:
    try:
        async with httpx.AsyncClient(timeout=45.0) as client:
            r = await client.post(
                f"{BASE_URL}{path}", json=body, headers={"x-api-key": api_key, "Content-Type": "application/json"}
            )
    except httpx.HTTPError as exc:
        raise PlatformError("network_error", f"Couldn't reach Exa: {exc}", 502, retryable=True) from None
    if r.status_code in (401, 403):
        raise PlatformError("auth_failed", "Exa rejected EXA_API_KEY. Check the key in .env.", 401)
    if r.status_code == 429:
        raise PlatformError("rate_limited", "Exa rate limit reached; try again shortly.", 429, retryable=True)
    if r.status_code >= 400:
        try:
            detail = r.json().get("error") or r.text
        except ValueError:
            detail = r.text
        raise PlatformError(
            "upstream_error", f"Exa error {r.status_code}: {str(detail)[:400]}", 502, retryable=r.status_code >= 500
        )
    return r.json()


async def search(
    api_key: str,
    *,
    query: str,
    num_results: int = 5,
    category: str | None = None,
    include_domains: list[str] | None = None,
    start_published_date: str | None = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "query": query,
        "type": "auto",
        "numResults": num_results,
        "contents": {"highlights": True},  # one content mode per request; highlights keep results compact
    }
    if category:
        body["category"] = category
    if include_domains:
        body["includeDomains"] = include_domains
    if start_published_date:
        body["startPublishedDate"] = start_published_date
    return await _post(api_key, "/search", body)


async def contents(api_key: str, *, urls: list[str], max_characters: int) -> dict[str, Any]:
    return await _post(api_key, "/contents", {"urls": urls, "text": {"maxCharacters": max_characters}})
