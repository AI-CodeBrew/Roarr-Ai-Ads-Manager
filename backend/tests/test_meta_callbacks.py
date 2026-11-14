"""Meta deauthorize / data-deletion callback smoke tests."""

import base64
import hashlib
import hmac
import json

import pytest
from httpx import AsyncClient

from app.config import get_settings


def _signed_request(payload: dict, secret: str) -> str:
    body = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    sig = hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest()
    encoded_sig = base64.urlsafe_b64encode(sig).decode().rstrip("=")
    return f"{encoded_sig}.{body}"


@pytest.fixture(autouse=True)
def _meta_secret(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("META_APP_SECRET", "test-secret")
    monkeypatch.setenv("PUBLIC_APP_URL", "https://roarr.fynktech.com")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_deauthorize(client: AsyncClient):
    sr = _signed_request({"user_id": "123", "algorithm": "HMAC-SHA256"}, "test-secret")
    r = await client.post("/api/meta/deauthorize", data={"signed_request": sr})
    assert r.status_code == 200
    assert r.json()["ok"] is True


@pytest.mark.asyncio
async def test_data_deletion(client: AsyncClient):
    sr = _signed_request({"user_id": "999", "algorithm": "HMAC-SHA256"}, "test-secret")
    r = await client.post("/api/meta/data-deletion", data={"signed_request": sr})
    assert r.status_code == 200
    body = r.json()
    assert "confirmation_code" in body
    assert body["url"].startswith("https://roarr.fynktech.com/data-deletion?code=")
    code = body["confirmation_code"]
    status = await client.get(f"/api/meta/data-deletion/{code}")
    assert status.status_code == 200
    assert status.json()["status"] == "completed"
