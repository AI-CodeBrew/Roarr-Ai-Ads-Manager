"""Meta ad creation support: full error details, connector health, dry-run validation, creative uploads."""

import io
import json
import uuid
from types import SimpleNamespace
from typing import Any

from PIL import Image

from app.agent.workspace_context import format_connections
from app.config import get_settings
from app.db.session import SessionLocal
from app.integrations.errors import PlatformError
from app.integrations.meta import client as meta_client
from app.services import assets as asset_svc
from app.services import connectors as connector_svc
from app.services import platform_data, sandbox_tokens
from app.tools import meta_creatives
from app.tools.meta_creatives import meta_upload_creative
from tests.conftest import signup

META_TOKEN = "EAAB" + "z" * 60


async def _workspace_with_meta(client) -> str:
    ws = (await signup(client))["workspaces"][0]["id"]
    r = await client.put(
        f"/api/workspaces/{ws}/connectors/meta", json={"access_token": META_TOKEN, "ad_account_id": "act_42"}
    )
    assert r.status_code == 200, r.text
    return ws


# ---- errors -----------------------------------------------------------------------------


def test_meta_error_keeps_the_real_reason():
    err = meta_client.error_from(
        {
            "message": "Invalid parameter",
            "type": "OAuthException",
            "code": 100,
            "error_subcode": 1870227,
            "error_user_title": "Advantage audience flag required",
            "error_user_msg": "To create your ad set, you need to enable or disable the Advantage audience feature.",
            "error_data": json.dumps({"blame_field_specs": [["targeting", "targeting_automation"]]}),
            "fbtrace_id": "AbC",
        },
        400,
        META_TOKEN,
    )
    assert err.code == "upstream_error"
    assert "subcode 1870227" in err.message and "Advantage audience flag required" in err.message
    assert "field: targeting.targeting_automation" in err.message
    d = err.as_dict()["details"]
    assert (
        d["meta_subcode"] == 1870227 and d["fields"] == ["targeting.targeting_automation"] and d["fbtrace_id"] == "AbC"
    )


def test_meta_error_codes_map_to_who_fixes_them():
    assert meta_client.error_from({"code": 31, "message": "pending action"}, 400).code == "needs_merchant_action"
    assert meta_client.error_from({"code": 200, "message": "Requires ads_management"}, 403).code == "permission_denied"
    assert meta_client.error_from({"code": 190, "message": "Session invalidated"}, 400).code == "auth_failed"
    assert meta_client.error_from({"code": 17, "message": "slow down"}, 400).retryable
    # tokens never leak through Meta's messages
    assert (
        META_TOKEN not in meta_client.error_from({"code": 1, "message": f"bad {META_TOKEN}"}, 400, META_TOKEN).message
    )


# ---- connector health -------------------------------------------------------------------


async def test_rejected_token_marks_connector_needs_reconnect(client, monkeypatch):
    ws = await _workspace_with_meta(client)

    async def rejected(**kw):
        raise meta_client.error_from({"code": 190, "message": "The session has been invalidated"}, 400)

    monkeypatch.setattr(meta_client, "request", rejected)
    async with SessionLocal() as db:
        try:
            await platform_data.meta_call(
                db, uuid.UUID(ws), method="GET", path="act_42/campaigns", params={}, allow_write=False
            )
        except PlatformError as exc:
            assert exc.code == "auth_failed"
    listed = (await client.get(f"/api/workspaces/{ws}/connectors")).json()
    meta = next(c for c in listed if c["provider"] == "meta")
    assert meta["status"] == "needs_reconnect"

    async with SessionLocal() as db:
        summary = await connector_svc.connection_summary(db, uuid.UUID(ws))
    text = format_connections(summary)
    assert "Meta" in text and "needs reconnecting" in text and "Connectors page" in text


async def test_save_refuses_page_tokens_and_keeps_warnings(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "connector_verify", True)
    ws = (await signup(client))["workspaces"][0]["id"]
    url = f"/api/workspaces/{ws}/connectors/meta"
    seen: dict[str, Any] = {}

    async def page_token(**kw):
        return {"me": {"id": "1", "name": "Sockscribe"}, "granted": [], "declined": [], "account": {"ok": True}}

    monkeypatch.setattr(meta_client, "inspect", page_token)
    r = await client.put(url, json={"access_token": META_TOKEN, "ad_account_id": "act_42"})
    assert r.status_code == 422
    assert "Page token" in r.json()["detail"]["fields"]["access_token"]

    async def no_account(**kw):
        return {
            "me": {"name": "Ali"},
            "granted": ["ads_read", "ads_management"],
            "declined": [],
            "account": {"ok": False, "error": "Unsupported get request"},
        }

    monkeypatch.setattr(meta_client, "inspect", no_account)
    r = await client.put(url, json={"access_token": META_TOKEN, "ad_account_id": "act_42"})
    assert r.status_code == 422 and "act_42" in r.json()["detail"]["fields"]["ad_account_id"]

    async def good_but_limited(**kw):
        seen.update(kw)
        return {
            "me": {"name": "Ahmad"},
            "granted": [
                "ads_management",
                "ads_read",
                "business_management",
                "pages_show_list",
                "pages_read_engagement",
            ],
            "declined": [],
            "account": {
                "ok": True,
                "name": "Easy Ads",
                "account_status": 1,
                "currency": "PKR",
                "funding_source_details": {"id": "1"},
            },
        }

    monkeypatch.setattr(meta_client, "inspect", good_but_limited)
    r = await client.put(url, json={"access_token": META_TOKEN, "ad_account_id": "act_42"})
    assert r.status_code == 200, r.text
    saved = r.json()
    assert saved["status"] == "connected" and "health" not in saved["config"]
    # The account's name from the check is kept for the Integrations card.
    assert saved["config"] == {"ad_account_id": "act_42", "ad_account_name": "Easy Ads"}
    assert saved["health"]["warnings"] == ["Missing permission pages_manage_ads: Roarr can't create ads for a Page."]
    assert seen["access_token"] == META_TOKEN and seen["ad_account_id"] == "act_42"
    assert META_TOKEN not in json.dumps(saved)

    # the agent is told about the limitation
    async with SessionLocal() as db:
        summary = await connector_svc.connection_summary(db, uuid.UUID(ws))
    assert "Limitation: Missing permission pages_manage_ads" in format_connections(summary)
    # the sandbox still gets plain config
    async with SessionLocal() as db:
        creds = await connector_svc.get_credentials(db, workspace_id=uuid.UUID(ws), provider="meta")
    assert creds["ad_account_id"] == "act_42" and creds["access_token"] == META_TOKEN

    # "Check connection" refreshes it; a now-broken token flips it to needs_reconnect
    async def broken(**kw):
        raise meta_client.error_from({"code": 190, "message": "expired"}, 400)

    monkeypatch.setattr(meta_client, "inspect", broken)
    r = await client.post(f"{url}/check")
    assert r.status_code == 200 and r.json()["status"] == "needs_reconnect"
    assert "rejected" in r.json()["health"]["error"]


# ---- validate (dry run) ------------------------------------------------------------------


async def test_sandbox_can_validate_creations_without_approval(client, monkeypatch):
    ws = await _workspace_with_meta(client)
    calls: list[dict[str, Any]] = []

    async def fake_request(**kw):
        calls.append(kw)
        return {"success": True}

    monkeypatch.setattr(meta_client, "request", fake_request)
    token = await sandbox_tokens.mint(workspace_id=uuid.UUID(ws), run_id=uuid.uuid4())
    auth = {"Authorization": f"Bearer {token}"}
    url = "/api/sandbox/v1/meta"

    params = {"name": "Floral Tea", "targeting": {"geo_locations": {"countries": ["PK"]}}}
    ok = await client.post(
        url, json={"method": "POST", "path": "act_42/adsets", "params": params, "validate_only": True}, headers=auth
    )
    assert ok.status_code == 200 and ok.json()["data"] == {"success": True}
    assert calls[-1]["method"] == "POST" and calls[-1]["params"]["execution_options"] == ["validate_only"]

    # the flag can't be spoofed off, and only creation edges can be "validated"
    forced = await client.post(
        url,
        json={"method": "POST", "path": "act_42/ads", "validate_only": True, "params": {"execution_options": []}},
        headers=auth,
    )
    assert forced.status_code == 200 and calls[-1]["params"]["execution_options"] == ["validate_only"]
    copies = await client.post(url, json={"method": "POST", "path": "123/copies", "validate_only": True}, headers=auth)
    assert copies.status_code == 400 and copies.json()["detail"]["code"] == "invalid_validation"
    real = await client.post(url, json={"method": "POST", "path": "act_42/adsets", "params": params}, headers=auth)
    assert real.status_code == 403 and real.json()["detail"]["code"] == "write_requires_approval"
    assert len(calls) == 2


# ---- uploading Roarr creatives ---------------------------------------------------------------


def _png() -> bytes:
    out = io.BytesIO()
    Image.new("RGBA", (64, 80), (200, 120, 80, 255)).save(out, format="WEBP")
    return out.getvalue()


async def test_upload_creative_sends_image_once(client, monkeypatch):
    ws = await _workspace_with_meta(client)
    uploads: list[dict[str, Any]] = []

    async def fake_upload_image(**kw):
        uploads.append(kw)
        return {"hash": "abc123", "url": "https://scontent.example/abc.jpg"}

    monkeypatch.setattr(meta_client, "upload_image", fake_upload_image)
    async with SessionLocal() as db:
        asset, _ = await asset_svc.create_asset(
            db,
            workspace_id=uuid.UUID(ws),
            conversation_id=None,
            created_by=None,
            kind="image",
            title="Floral Tea feed 4:5",
            data=_png(),
            content_type="image/webp",
        )
    runtime = SimpleNamespace(context=SimpleNamespace(workspace_id=ws))
    out = json.loads(await meta_upload_creative.coroutine(asset=str(asset.id), runtime=runtime))
    assert out["ok"] and out["image_hash"] == "abc123" and out["ad_account_id"] == "act_42"
    assert uploads[0]["ad_account_id"] == "act_42" and uploads[0]["access_token"] == META_TOKEN
    assert uploads[0]["filename"].endswith(".jpg")  # Meta takes JPEG/PNG: the opaque WEBP became a JPEG
    assert Image.open(io.BytesIO(uploads[0]["data"])).format == "JPEG"

    again = json.loads(await meta_upload_creative.coroutine(asset=str(asset.id), runtime=runtime))
    assert again["already_uploaded"] and again["image_hash"] == "abc123" and len(uploads) == 1

    missing = json.loads(await meta_upload_creative.coroutine(asset=str(uuid.uuid4()), runtime=runtime))
    assert not missing["ok"] and missing["error"]["code"] == "not_found"


async def test_upload_creative_video_gets_thumbnail_and_waits(client, monkeypatch):
    ws = await _workspace_with_meta(client)
    statuses = iter(["processing", "ready"])

    async def fake_upload_video(**kw):
        return "vid-9"

    async def fake_upload_image(**kw):
        return {"hash": "thumb-1", "url": None}

    async def fake_request(**kw):
        assert kw["path"] == "vid-9"
        return {"status": {"video_status": next(statuses)}}

    async def fake_frames(data, count=4, width=768):
        return [b"jpeg-bytes"]

    monkeypatch.setattr(meta_client, "upload_video", fake_upload_video)
    monkeypatch.setattr(meta_client, "upload_image", fake_upload_image)
    monkeypatch.setattr(meta_client, "request", fake_request)
    monkeypatch.setattr(meta_creatives.media, "frames", fake_frames)
    monkeypatch.setattr(meta_creatives, "VIDEO_POLL", 0)
    async with SessionLocal() as db:
        asset, _ = await asset_svc.create_asset(
            db,
            workspace_id=uuid.UUID(ws),
            conversation_id=None,
            created_by=None,
            kind="video",
            title="Doodh Pilai",
            data=b"\x00\x00\x00\x18ftypmp42",
            content_type="video/mp4",
        )
    runtime = SimpleNamespace(context=SimpleNamespace(workspace_id=ws))
    out = json.loads(await meta_upload_creative.coroutine(asset=str(asset.id), runtime=runtime))
    assert out["ok"] and out["video_id"] == "vid-9" and out["thumbnail_image_hash"] == "thumb-1"
    assert out["status"] == "ready" and "note" not in out
