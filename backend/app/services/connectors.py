"""Connector credentials, entered manually by the merchant.

Each provider declares which fields are secret (never returned to the UI) and
which are plain config (returned to the UI). On save (and on "Check connection")
the token is checked with the platform: a token that can't work is refused with a
plain explanation; one that works but lacks something is saved with warnings in
`config["health"]`, shown on the Connectors page and to the agent.
"""

import re
import uuid
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import ConnectorCredential
from app.integrations.errors import PlatformError
from app.integrations.meta import client as meta_client
from app.integrations.shopify import client as shopify_client

Provider = Literal["shopify", "meta"]


class ShopifyCredentials(BaseModel):
    shop_domain: str = Field(title="Shop domain", description="your-store.myshopify.com")
    access_token: str = Field(min_length=10, title="Admin API access token", description="shpat_…")

    @field_validator("shop_domain")
    @classmethod
    def _domain(cls, v: str) -> str:
        v = v.strip().lower().removeprefix("https://").removeprefix("http://").split("/")[0]
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*\.myshopify\.com", v):
            raise ValueError("Must look like your-store.myshopify.com")
        return v

    @field_validator("access_token")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()


class MetaCredentials(BaseModel):
    access_token: str = Field(min_length=20, title="Access token", description="System user or long-lived token")
    ad_account_id: str = Field(title="Ad account ID", description="act_1234567890")
    # Resolved during OAuth connect — Pages come from the ad account (promote_pages), not a Page picker.
    business_id: str | None = Field(default=None, title="Business portfolio ID", description="Optional")
    page_id: str | None = Field(default=None, title="Facebook Page ID", description="Auto-filled from ad account")

    @field_validator("access_token")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()

    @field_validator("ad_account_id")
    @classmethod
    def _account(cls, v: str) -> str:
        digits = v.strip().removeprefix("act_")
        if not digits.isdigit():
            raise ValueError("Must be a numeric ad account id, optionally prefixed with act_")
        return f"act_{digits}"

    @field_validator("business_id", "page_id", mode="before")
    @classmethod
    def _optional_id(cls, v: Any) -> str | None:
        if v is None:
            return None
        s = str(v).strip()
        return s or None


@dataclass(frozen=True)
class ProviderSpec:
    name: str
    description: str
    schema: type[BaseModel]
    secret_fields: tuple[str, ...]


PROVIDERS: dict[str, ProviderSpec] = {
    "shopify": ProviderSpec(
        name="Shopify",
        description="Store, products and orders.",
        schema=ShopifyCredentials,
        secret_fields=("access_token",),
    ),
    "meta": ProviderSpec(
        name="Meta",
        description="Facebook & Instagram ads.",
        schema=MetaCredentials,
        secret_fields=("access_token",),
    ),
}


class ConnectorCheckError(ValueError):
    """The token can't work: refused, with the message keyed by the form field it concerns."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field, self.message = field, message


# What Roarr uses from Meta, and what each missing permission stops.
META_PERMISSIONS = {
    "ads_management": "change ads (pause, budgets, create campaigns and ads)",
    "ads_read": "read ad results",
    "business_management": "see the Business's Pages, pixels and catalogs",
    "pages_show_list": "see the Facebook Pages to advertise for",
    "pages_read_engagement": "use a Page in new ads",
    "pages_manage_ads": "create ads for a Page",
}
META_ACCOUNT_STATUS = {
    1: "active",
    2: "disabled",
    3: "unsettled (unpaid balance)",
    7: "pending risk review",
    8: "pending settlement",
    9: "in grace period",
    100: "pending closure",
    101: "closed",
}
SHOPIFY_SCOPES = {
    "read_products": "read products",
    "read_orders": "read orders and sales",
    "write_products": "change products and prices",
}
SYSTEM_USER_HINT = (
    "Create a system user token in Meta Business Settings (Users → System users → Generate new token) with "
    "ads_management, ads_read, business_management, pages_show_list, pages_read_engagement and "
    "pages_manage_ads, and assign the system user to the ad account and the Page."
)


def _now() -> str:
    from datetime import UTC, datetime

    return datetime.now(UTC).isoformat(timespec="seconds")


async def check_meta(access_token: str, ad_account_id: str) -> dict[str, Any]:
    try:
        info = await meta_client.inspect(
            access_token=access_token, api_version=get_settings().meta_api_version, ad_account_id=ad_account_id
        )
    except PlatformError as exc:
        if exc.code == "network_error":
            return {"checked_at": _now(), "warnings": ["Couldn't reach Meta to check this token. Saved unchecked."]}
        raise ConnectorCheckError("access_token", f"Meta rejected this token. {SYSTEM_USER_HINT}") from None
    granted = set(info["granted"])
    if not granted & {"ads_read", "ads_management"}:
        raise ConnectorCheckError(
            "access_token",
            f'This token has no access to ads (it belongs to "{info["me"].get("name")}" and looks like a Page '
            f"token). {SYSTEM_USER_HINT}",
        )
    account = info["account"]
    if not account.get("ok"):
        raise ConnectorCheckError(
            "ad_account_id",
            f"This token can't open ad account {ad_account_id}: {account.get('error')}. Check the id, and that "
            "the token's user is assigned to this ad account.",
        )
    warnings = [
        f"Missing permission {p}: Roarr can't {what}." for p, what in META_PERMISSIONS.items() if p not in granted
    ]
    status = account.get("account_status")
    if status not in (None, 1):
        warnings.append(f"The ad account is {META_ACCOUNT_STATUS.get(status, f'in status {status}')}: ads won't run.")
    if not account.get("funding_source_details"):
        warnings.append("No payment method is visible on the ad account: ads can't spend until one is added.")
    return {
        "checked_at": _now(),
        "token_name": info["me"].get("name"),
        "account_name": account.get("name"),
        "currency": account.get("currency"),
        "granted": sorted(granted),
        "warnings": warnings,
    }


async def check_shopify(shop_domain: str, access_token: str) -> dict[str, Any]:
    try:
        scopes = await shopify_client.access_scopes(shop_domain=shop_domain, access_token=access_token)
    except PlatformError as exc:
        if exc.code == "network_error":
            return {"checked_at": _now(), "warnings": ["Couldn't reach Shopify to check this token. Saved unchecked."]}
        if exc.code == "not_found":
            raise ConnectorCheckError("shop_domain", f"No Shopify store at {shop_domain}.") from None
        raise ConnectorCheckError(
            "access_token", "Shopify rejected this token. Copy the Admin API access token (shpat_…) of your app again."
        ) from None
    have = set(scopes)
    warnings = [f"Missing scope {s}: Roarr can't {what}." for s, what in SHOPIFY_SCOPES.items() if s not in have]
    shop_name: str | None = None
    try:
        body = await shopify_client.graphql(
            shop_domain=shop_domain,
            access_token=access_token,
            api_version=get_settings().shopify_api_version,
            query="{ shop { name } }",
        )
        shop_name = ((body.get("data") or {}).get("shop") or {}).get("name") or None
    except PlatformError:
        pass  # scopes already proved the token; name is display-only
    out: dict[str, Any] = {"checked_at": _now(), "granted": scopes, "warnings": warnings}
    if shop_name:
        out["shop_name"] = shop_name
        out["account_name"] = shop_name  # same shape as Meta health for the UI
    return out


async def check(provider: str, creds: dict[str, Any]) -> dict[str, Any]:
    if provider == "meta":
        return await check_meta(creds["access_token"], creds["ad_account_id"])
    return await check_shopify(creds["shop_domain"], creds["access_token"])


def _hint(secret: str) -> str:
    return f"••••{secret[-4:]}" if len(secret) >= 8 else "••••"


def describe(provider: str, row: ConnectorCredential | None) -> dict[str, Any]:
    spec = PROVIDERS[provider]
    # Manual paste form: only required creds. business_id / page_id come from OAuth (ad account → promote_pages).
    oauth_only = {"business_id", "page_id"} if provider == "meta" else set()
    fields = [
        {
            "name": name,
            "label": f.title or name.replace("_", " ").capitalize(),
            "secret": name in spec.secret_fields,
            "placeholder": (f.description or ""),
        }
        for name, f in spec.schema.model_fields.items()
        if name not in oauth_only
    ]
    out: dict[str, Any] = {
        "provider": provider,
        "name": spec.name,
        "description": spec.description,
        "fields": fields,
        "status": "disconnected",
        "config": {},
        "health": None,
        "secret_hints": {},
        "updated_at": None,
    }
    if row:
        secrets = row.secrets or {}
        config = {k: v for k, v in (row.config or {}).items() if k != "health"}
        health = (row.config or {}).get("health") or {}
        # Surface auto-resolved portfolio / Page when present (read-only in the UI field list).
        for name in oauth_only:
            if config.get(name):
                label = spec.schema.model_fields[name].title or name
                fields.append({"name": name, "label": label, "secret": False, "placeholder": ""})

        # Inject display-only names under the right parent field (shop domain / business portfolio).
        display_fields: list[dict[str, Any]] = []
        for f in fields:
            display_fields.append(f)
            if provider == "shopify" and f["name"] == "shop_domain":
                shop_name = config.get("shop_name") or health.get("shop_name") or health.get("account_name")
                if shop_name:
                    display_fields.append(
                        {
                            "name": "shop_name",
                            "label": "Store name",
                            "secret": False,
                            "placeholder": "",
                            "value": shop_name,
                        }
                    )
            if provider == "meta" and f["name"] == "business_id":
                ad_name = config.get("ad_account_name") or health.get("account_name")
                if ad_name:
                    display_fields.append(
                        {
                            "name": "ad_account_name",
                            "label": "Ad account",
                            "secret": False,
                            "placeholder": "",
                            "value": ad_name,
                        }
                    )
        # Meta without a business_id: still show the ad account name under the ad account id.
        if provider == "meta" and not config.get("business_id"):
            ad_name = config.get("ad_account_name") or health.get("account_name")
            if ad_name and not any(f["name"] == "ad_account_name" for f in display_fields):
                rebuilt: list[dict[str, Any]] = []
                for f in display_fields:
                    rebuilt.append(f)
                    if f["name"] == "ad_account_id":
                        rebuilt.append(
                            {
                                "name": "ad_account_name",
                                "label": "Ad account",
                                "secret": False,
                                "placeholder": "",
                                "value": ad_name,
                            }
                        )
                display_fields = rebuilt

        out.update(
            status=row.status,
            config=config,
            health=health or None,
            secret_hints={k: _hint(v) for k, v in secrets.items()},
            updated_at=row.updated_at.isoformat() if row.updated_at else None,
            fields=display_fields,
        )
    return out


async def list_connectors(db: AsyncSession, workspace_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = (await db.scalars(select(ConnectorCredential).where(ConnectorCredential.workspace_id == workspace_id))).all()
    by_provider = {r.provider: r for r in rows}
    return [describe(p, by_provider.get(p)) for p in PROVIDERS]


async def save_credentials(
    db: AsyncSession, *, workspace_id: uuid.UUID, user_id: uuid.UUID, provider: str, payload: dict[str, Any]
) -> dict[str, Any]:
    spec = PROVIDERS[provider]
    creds = spec.schema.model_validate(payload).model_dump(exclude_none=True)
    secrets = {k: v for k, v in creds.items() if k in spec.secret_fields}
    config = {k: v for k, v in creds.items() if k not in spec.secret_fields}
    # Display-only fields (not in the credentials schema) still get stored in config.
    for key in ("ad_account_name", "shop_name"):
        if payload.get(key):
            config[key] = str(payload[key]).strip()
    if get_settings().connector_verify:
        config["health"] = await check(provider, creds)  # raises ConnectorCheckError if it can't work
        # Keep stable display names on the card even when health is later refreshed.
        health = config.get("health") or {}
        if provider == "meta" and health.get("account_name"):
            config["ad_account_name"] = health["account_name"]
        if provider == "shopify" and health.get("shop_name"):
            config["shop_name"] = health["shop_name"]

    row = await db.scalar(
        select(ConnectorCredential).where(
            ConnectorCredential.workspace_id == workspace_id, ConnectorCredential.provider == provider
        )
    )
    if row is None:
        row = ConnectorCredential(workspace_id=workspace_id, provider=provider, created_by=user_id)
        db.add(row)
    row.secrets = secrets
    row.config = config
    row.status = "connected"
    await db.commit()
    await db.refresh(row)
    return describe(provider, row)


async def recheck(db: AsyncSession, *, workspace_id: uuid.UUID, provider: str) -> dict[str, Any] | None:
    """Check the saved token again (after the merchant fixed permissions in Meta, say)."""
    row = await db.scalar(
        select(ConnectorCredential).where(
            ConnectorCredential.workspace_id == workspace_id, ConnectorCredential.provider == provider
        )
    )
    if row is None:
        return None
    creds = {**row.config, **(row.secrets or {})}
    try:
        health = await check(provider, creds)
        row.status = "connected"
    except ConnectorCheckError as exc:
        health = {"checked_at": _now(), "error": exc.message, "warnings": []}
        row.status = "needs_reconnect"
    next_config = {**row.config, "health": health}
    if provider == "meta" and health.get("account_name"):
        next_config["ad_account_name"] = health["account_name"]
    if provider == "shopify" and health.get("shop_name"):
        next_config["shop_name"] = health["shop_name"]
    row.config = next_config
    await db.commit()
    await db.refresh(row)
    return describe(provider, row)


async def delete_credentials(db: AsyncSession, *, workspace_id: uuid.UUID, provider: str) -> None:
    await db.execute(
        delete(ConnectorCredential).where(
            ConnectorCredential.workspace_id == workspace_id, ConnectorCredential.provider == provider
        )
    )
    await db.commit()


async def get_credentials(db: AsyncSession, *, workspace_id: uuid.UUID, provider: str) -> dict[str, Any] | None:
    """Decrypted secrets + config, for tools/integrations (never for the UI)."""
    row = await db.scalar(
        select(ConnectorCredential).where(
            ConnectorCredential.workspace_id == workspace_id, ConnectorCredential.provider == provider
        )
    )
    if row is None:
        return None
    return {**row.config, **(row.secrets or {})}


async def connection_summary(db: AsyncSession, workspace_id: uuid.UUID) -> list[dict[str, Any]]:
    """Non-secret connection status per provider, for the agent's context."""
    rows = (await db.scalars(select(ConnectorCredential).where(ConnectorCredential.workspace_id == workspace_id))).all()
    by_provider = {r.provider: r for r in rows}
    out = []
    for provider, spec in PROVIDERS.items():
        row = by_provider.get(provider)
        out.append(
            {
                "provider": provider,
                "name": spec.name,
                "description": spec.description,
                "connected": bool(row and row.status == "connected"),
                "needs_reconnect": bool(row and row.status == "needs_reconnect"),
                "details": {k: v for k, v in (row.config or {}).items() if k != "health"} if row else {},
                "warnings": list(((row.config or {}).get("health") or {}).get("warnings") or []) if row else [],
            }
        )
    return out
