"""Shopify Admin GraphQL API."""

import asyncio
from typing import Any

import httpx
from graphql import GraphQLError, OperationType, parse
from graphql.language import OperationDefinitionNode

from app.integrations.errors import PlatformError


def is_mutation(query: str) -> bool:
    """True if the document contains a mutation. Raises PlatformError if it isn't valid GraphQL."""
    try:
        doc = parse(query)
    except GraphQLError as exc:
        raise PlatformError("invalid_query", f"Invalid GraphQL: {exc.message}") from None
    ops = [d for d in doc.definitions if isinstance(d, OperationDefinitionNode)]
    if not ops:
        raise PlatformError("invalid_query", "The document has no query or mutation")
    return any(op.operation == OperationType.MUTATION for op in ops)


def _throttled(body: dict[str, Any]) -> bool:
    return any((e.get("extensions") or {}).get("code") == "THROTTLED" for e in body.get("errors") or [])


async def graphql(
    *, shop_domain: str, access_token: str, api_version: str, query: str, variables: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Run a GraphQL document. Returns Shopify's full response ({data, errors, extensions})."""
    url = f"https://{shop_domain}/admin/api/{api_version}/graphql.json"
    headers = {"X-Shopify-Access-Token": access_token, "Content-Type": "application/json"}
    payload = {"query": query, "variables": variables or {}}
    async with httpx.AsyncClient(timeout=60.0) as client:
        for attempt in range(3):
            try:
                r = await client.post(url, json=payload, headers=headers)
            except httpx.HTTPError as exc:
                raise PlatformError("network_error", f"Couldn't reach Shopify: {exc}", 502, retryable=True) from None
            if r.status_code in (401, 403):
                raise PlatformError(
                    "auth_failed",
                    "Shopify rejected the access token. The merchant needs to update it on the Connectors page.",
                    401,
                )
            if r.status_code == 404:
                raise PlatformError(
                    "not_found", f"Shopify store or API version not found ({shop_domain}, {api_version}).", 404
                )
            body = r.json() if r.content else {}
            if (r.status_code == 429 or _throttled(body)) and attempt < 2:
                await asyncio.sleep(2.0 * (attempt + 1))
                continue
            if r.status_code >= 400:
                raise PlatformError(
                    "upstream_error",
                    f"Shopify returned {r.status_code}: {r.text[:500]}",
                    502,
                    retryable=r.status_code >= 500,
                )
            return body
    raise PlatformError("rate_limited", "Shopify is rate limiting requests; try a smaller query.", 429, retryable=True)


async def access_scopes(*, shop_domain: str, access_token: str) -> list[str]:
    """The permissions the token was granted (e.g. read_products, write_products)."""
    url = f"https://{shop_domain}/admin/oauth/access_scopes.json"
    async with httpx.AsyncClient(timeout=20.0) as client:
        try:
            r = await client.get(url, headers={"X-Shopify-Access-Token": access_token})
        except httpx.HTTPError as exc:
            raise PlatformError("network_error", f"Couldn't reach Shopify: {exc}", 502, retryable=True) from None
    if r.status_code in (401, 403):
        raise PlatformError("auth_failed", "Shopify rejected this access token.", 401)
    if r.status_code == 404:
        raise PlatformError("not_found", f"No Shopify store at {shop_domain}.", 404)
    if r.status_code >= 400:
        raise PlatformError("upstream_error", f"Shopify returned {r.status_code}: {r.text[:300]}", 502)
    return sorted(s["handle"] for s in (r.json().get("access_scopes") or []) if s.get("handle"))
