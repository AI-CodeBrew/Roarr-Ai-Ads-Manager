#!/usr/bin/env python3
"""Make Marketing API test calls that count toward Meta App Review.

Usage:
  export META_USER_TOKEN='EAAB...'   # Graph API Explorer token with ads_read, ads_management, etc.
  export META_AD_ACCOUNT_ID='act_123'  # or 123 (act_ added automatically)
  export META_PAGE_ID='123'            # optional, for pages_* calls
  python scripts/meta_app_review_calls.py

Needs ~500 successful Marketing API calls for Marketing API Access Tier
(and at least 1 each for ads_read / ads_management / business_management /
pages_show_list / pages_read_engagement). Meta can take up to 24h to show counts.
"""

from __future__ import annotations

import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = os.environ.get("META_API_VERSION", "v24.0")
TOKEN = os.environ.get("META_USER_TOKEN", "").strip()
AD = os.environ.get("META_AD_ACCOUNT_ID", "").strip()
PAGE = os.environ.get("META_PAGE_ID", "").strip()
TARGET = int(os.environ.get("META_CALL_TARGET", "520"))


def act_id(raw: str) -> str:
    raw = raw.strip()
    return raw if raw.startswith("act_") else f"act_{raw}"


def get(path: str, params: dict[str, str] | None = None) -> tuple[int, str]:
    q = {"access_token": TOKEN}
    if params:
        q.update(params)
    url = f"https://graph.facebook.com/{API}/{path.lstrip('?')}?{urllib.parse.urlencode(q)}"
    # path may already include query-ish fields; keep simple:
    if path.startswith("http"):
        url = path
    else:
        url = f"https://graph.facebook.com/{API}/{path}?{urllib.parse.urlencode(q)}"
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")[:300]
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")[:300]
        return e.code, body


def main() -> int:
    if not TOKEN or not AD:
        print("Set META_USER_TOKEN and META_AD_ACCOUNT_ID", file=sys.stderr)
        return 2

    account = act_id(AD)
    ok = 0
    fail = 0

    # One-shot permission probes (count toward per-permission test calls)
    probes = [
        ("me", {"fields": "id,name"}),
        ("me/businesses", {"fields": "id,name", "limit": "5"}),
        ("me/accounts", {"fields": "id,name", "limit": "5"}),
        (f"{account}", {"fields": "id,name,account_status,currency"}),
        (f"{account}/campaigns", {"fields": "id,name,status", "limit": "5"}),
        (f"{account}/insights", {"fields": "spend,impressions,clicks", "date_preset": "last_7d"}),
    ]
    if PAGE:
        probes.append((PAGE, {"fields": "id,name,fan_count"}))
        probes.append((f"{PAGE}/posts", {"fields": "id,message", "limit": "3"}))
        # pages_manage_ads — Page-associated promote context + ads list
        probes.append((f"{account}/promote_pages", {"fields": "id,name", "limit": "5"}))
        probes.append(
            (f"{account}/ads", {"fields": "id,name,status,creative{object_story_id}", "limit": "5"})
        )

    print("Permission probes…")
    for path, params in probes:
        status, body = get(path, params)
        print(f"  {status} {path}")
        if 200 <= status < 300:
            ok += 1
        else:
            fail += 1
            print(f"    {body}")

    print(f"\nBurning Marketing API reads toward {TARGET} calls on {account}…")
    while ok + fail < TARGET:
        # Cheap, valid insights reads — each counts as a Marketing API call
        status, body = get(
            f"{account}/insights",
            {"fields": "spend,impressions,reach,clicks,cpm,cpc", "date_preset": "last_7d", "level": "account"},
        )
        if 200 <= status < 300:
            ok += 1
        else:
            fail += 1
            if fail <= 5:
                print(f"  fail {status}: {body}")
            if fail > 50 and ok == 0:
                print("Too many failures; fix token/permissions/ad account and retry.", file=sys.stderr)
                return 1
        total = ok + fail
        if total % 25 == 0 or total >= TARGET:
            rate = (fail / total * 100) if total else 0
            print(f"  {total}/{TARGET}  ok={ok} fail={fail} err_rate={rate:.1f}%")
        time.sleep(0.05)  # be polite; raise delay if you hit rate limits

    total = ok + fail
    err = fail / total * 100 if total else 100
    print(f"\nDone: {ok} ok, {fail} fail, error rate {err:.1f}%")
    print("Meta App Review counters can take up to 24 hours to update.")
    return 0 if err < 15 and ok >= 500 else (0 if ok > 0 else 1)


if __name__ == "__main__":
    raise SystemExit(main())
