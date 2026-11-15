"""Roarr data SDK, available inside the agent's sandbox.

    from roarr import shopify, meta

    data = shopify.query("{ shop { name currencyCode } }")
    for order in shopify.paginate(ORDERS_QUERY, {"q": "created_at:>=2026-09-01"}, path="orders"):
        ...

    acct = meta.ad_account()                       # "act_123…" of the connected account
    rows = meta.get_all(f"{acct}/insights", {"level": "campaign", "date_preset": "last_7d",
        "fields": "campaign_name,spend,impressions,reach,cpc,cpm,inline_link_click_ctr,"
                  "actions,action_values,purchase_roas,video_thruplay_watched_actions"})

Credentials never live here: calls go to Roarr's data proxy with a short-lived token that
only allows reads. Changing data (Shopify mutations, Meta POST/DELETE) raises
WriteNeedsApproval: use the `shopify_write` / `meta_write` tools instead, which ask the
merchant to approve.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from collections.abc import Iterator
from typing import Any

__all__ = ["RoarrError", "WriteNeedsApproval", "shopify", "meta"]  # diagnose: from roarr.diagnose import …


class RoarrError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"[{code}] {message}")
        self.code, self.message = code, message


class WriteNeedsApproval(RoarrError):
    pass


def _call(path: str, payload: dict[str, Any]) -> Any:
    base = os.environ.get("ROARR_PROXY_URL", "").rstrip("/")
    token = os.environ.get("ROARR_TOKEN", "")
    if not base or not token:
        raise RoarrError("no_access", "Platform access is only available inside a Roarr agent run.")
    req = urllib.request.Request(
        f"{base}/api/sandbox/v1{path}",
        data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=170) as resp:
            return json.loads(resp.read())["data"]
    except urllib.error.HTTPError as exc:
        try:
            detail = json.loads(exc.read()).get("detail")
        except ValueError:
            detail = None
        if isinstance(detail, dict):
            cls = WriteNeedsApproval if detail.get("code") == "write_requires_approval" else RoarrError
            raise cls(detail.get("code", "error"), detail.get("message", str(detail))) from None
        raise RoarrError("http_error", f"{exc.code}: {detail or exc.reason}") from None
    except urllib.error.URLError as exc:
        raise RoarrError("unreachable", f"Couldn't reach the Roarr data proxy: {exc.reason}") from None


class _Shopify:
    def raw(self, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        """Full response: {"data", "errors", "extensions": {"cost": ...}}."""
        return _call("/shopify/graphql", {"query": query, "variables": variables or {}})

    def query(self, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        """Run a read query and return `data`. Raises RoarrError on GraphQL errors."""
        body = self.raw(query, variables)
        if body.get("errors") and not body.get("data"):
            raise RoarrError("graphql_error", json.dumps(body["errors"])[:2000])
        return body.get("data") or {}

    def paginate(
        self, query: str, variables: dict[str, Any] | None = None, *, path: str, max_pages: int = 50
    ) -> Iterator[dict[str, Any]]:
        """Yield every node of a connection. The query must take `$cursor: String`, pass
        `after: $cursor`, and select `pageInfo { hasNextPage endCursor }` plus `nodes` (or edges).
        `path` is the dotted path to the connection in `data`, e.g. "orders" or "product.variants".
        """
        cursor = None
        for _ in range(max_pages):
            data = self.query(query, {**(variables or {}), "cursor": cursor})
            conn: Any = data
            for key in path.split("."):
                conn = (conn or {}).get(key)
            if not conn:
                return
            nodes = conn.get("nodes") or [e["node"] for e in conn.get("edges") or []]
            yield from nodes
            info = conn.get("pageInfo") or {}
            if not info.get("hasNextPage"):
                return
            cursor = info.get("endCursor")


class _Meta:
    def get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """GET a Graph API path, e.g. "me/adaccounts" or "act_123/campaigns"."""
        return _call("/meta", {"method": "GET", "path": path, "params": params or {}})

    def get_all(self, path: str, params: dict[str, Any] | None = None, *, max_pages: int = 50) -> list[dict]:
        """GET and follow cursor pagination; returns the concatenated `data` rows."""
        rows: list[dict] = []
        params = dict(params or {})
        for _ in range(max_pages):
            page = self.get(path, params)
            rows.extend(page.get("data") or [])
            after = ((page.get("paging") or {}).get("cursors") or {}).get("after")
            if not after or not (page.get("paging") or {}).get("next"):
                break
            params["after"] = after
        return rows

    def ad_account(self) -> str:
        """The connected ad account id, e.g. "act_1234567890"."""
        return _call("/meta/account", {})["ad_account_id"]

    def validate(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        """Dry-run creating a campaign, ad set, creative or ad: `path` is "act_123/campaigns", "…/adsets",
        "…/adcreatives" or "…/ads", `params` exactly what meta_write would send. Meta checks every field and
        creates nothing (no approval needed). Returns {"success": True}; raises RoarrError with Meta's
        reason (and the field it blames) if the real call would fail."""
        return _call("/meta", {"method": "POST", "path": path, "params": params or {}, "validate_only": True})

    def post(self, *_: Any, **__: Any) -> Any:
        raise WriteNeedsApproval("write_requires_approval", "Changing ads needs the merchant's approval: call the "
                                 "`meta_write` tool with the method, path, params and a one-line reason.")

    delete = post


shopify = _Shopify()
meta = _Meta()
