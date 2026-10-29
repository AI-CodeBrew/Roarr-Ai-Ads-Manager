"""Connector credentials, entered manually by the merchant.

Each provider declares which fields are secret (never returned to the UI) and
which are plain config (returned to the UI). Nothing is called on save — no
validation against the provider API, no sync. That comes later.
"""

import re
import uuid
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ConnectorCredential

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


def _hint(secret: str) -> str:
    return f"••••{secret[-4:]}" if len(secret) >= 8 else "••••"


def describe(provider: str, row: ConnectorCredential | None) -> dict[str, Any]:
    spec = PROVIDERS[provider]
    fields = [
        {
            "name": name,
            "label": f.title or name.replace("_", " ").capitalize(),
            "secret": name in spec.secret_fields,
            "placeholder": (f.description or ""),
        }
        for name, f in spec.schema.model_fields.items()
    ]
    out: dict[str, Any] = {
        "provider": provider,
        "name": spec.name,
        "description": spec.description,
        "fields": fields,
        "status": "disconnected",
        "config": {},
        "secret_hints": {},
        "updated_at": None,
    }
    if row:
        secrets = row.secrets or {}
        out.update(
            status=row.status,
            config=row.config,
            secret_hints={k: _hint(v) for k, v in secrets.items()},
            updated_at=row.updated_at.isoformat() if row.updated_at else None,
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
    creds = spec.schema.model_validate(payload).model_dump()
    secrets = {k: v for k, v in creds.items() if k in spec.secret_fields}
    config = {k: v for k, v in creds.items() if k not in spec.secret_fields}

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
                "details": dict(row.config) if row else {},
            }
        )
    return out
