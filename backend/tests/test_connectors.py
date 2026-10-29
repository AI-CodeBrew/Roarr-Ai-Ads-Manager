import uuid

from sqlalchemy import select

from app.db.models import ConnectorCredential
from app.db.session import SessionLocal
from app.services.connectors import get_credentials
from tests.conftest import signup

TOKEN = "shpat_0123456789abcdef0123456789abcdef"
META_TOKEN = "EAAB" + "x" * 60 + "WXYZ"


async def test_connectors_lifecycle(client):
    me = await signup(client)
    ws = me["workspaces"][0]["id"]
    base = f"/api/workspaces/{ws}/connectors"

    listed = (await client.get(base)).json()
    assert [c["provider"] for c in listed] == ["shopify", "meta"]
    assert all(c["status"] == "disconnected" for c in listed)

    bad = await client.put(f"{base}/shopify", json={"shop_domain": "not a domain", "access_token": TOKEN})
    assert bad.status_code == 422 and "shop_domain" in bad.json()["detail"]["fields"]

    r = await client.put(
        f"{base}/shopify", json={"shop_domain": "https://My-Store.myshopify.com/", "access_token": TOKEN}
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "connected"
    assert body["config"] == {"shop_domain": "my-store.myshopify.com"}
    assert body["secret_hints"]["access_token"] == "••••cdef"
    assert TOKEN not in r.text

    r = await client.put(f"{base}/meta", json={"access_token": META_TOKEN, "ad_account_id": "1234567890"})
    assert r.json()["config"] == {"ad_account_id": "act_1234567890"}

    async with SessionLocal() as db:
        row = await db.scalar(select(ConnectorCredential).where(ConnectorCredential.provider == "shopify"))
        assert row.secrets == {"access_token": TOKEN} and "access_token" not in row.config
        creds = await get_credentials(db, workspace_id=uuid.UUID(ws), provider="shopify")
        assert creds == {"shop_domain": "my-store.myshopify.com", "access_token": TOKEN}

    # Re-saving updates in place
    await client.put(f"{base}/shopify", json={"shop_domain": "other.myshopify.com", "access_token": TOKEN + "9"})
    async with SessionLocal() as db:
        assert len((await db.scalars(select(ConnectorCredential))).all()) == 2

    assert (await client.delete(f"{base}/shopify")).status_code == 204
    statuses = {c["provider"]: c["status"] for c in (await client.get(base)).json()}
    assert statuses == {"shopify": "disconnected", "meta": "connected"}


async def test_workspace_isolation(client):
    me = await signup(client)
    ws = me["workspaces"][0]["id"]
    await client.post("/api/auth/logout")
    await signup(client, email="other@store.com", name="Omar")
    assert (await client.get(f"/api/workspaces/{ws}/connectors")).status_code == 404
    assert (await client.get(f"/api/workspaces/{ws}/conversations")).status_code == 404


async def test_unknown_provider(client):
    ws = (await signup(client))["workspaces"][0]["id"]
    assert (await client.put(f"/api/workspaces/{ws}/connectors/tiktok", json={})).status_code == 404
