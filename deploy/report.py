"""Read-only troubleshooting report: failed Meta/Shopify actions, connector permissions, failed runs.

Run on the server, from the repository folder:
    docker compose -f docker-compose.prod.yml exec -T -e DAYS=14 backend python - < deploy/report.py > ~/roarr-report.txt

Changes nothing. Prints no tokens or API keys: it calls Meta's /me/permissions and Shopify's
access_scopes with each workspace's stored token and shows only the permission names.
"""

import asyncio
import json
import os
import re
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any

import asyncpg
import httpx

from app.config import get_settings

DAYS = int(os.environ.get("DAYS", "14"))
SECRETS = re.compile(r"(EAA[A-Za-z0-9]{10,}|shpat_[0-9a-f]{10,}|shpca_[0-9a-f]{10,}|sk-[A-Za-z0-9_-]{10,}|AIza[0-9A-Za-z_-]{10,})")
# Signs of a refused or failed platform call inside a tool's output.
TROUBLE = re.compile(
    r'"ok":\s*false|permission|not authori[sz]ed|unauthori[sz]ed|access denied|\(#\d+\)|upstream_error|auth_failed|'
    r"blocked_path|invalid_path|rate_limited|WriteNeedsApproval|Meta error|Shopify error|requires .*scope|"
    r"access scope|Traceback|PlatformError|HTTPError|status(?:_code)?[\"']?:?\s*(?:4\d\d|5\d\d)",
    re.I,
)
ASK = re.compile(r"publish|launch|go live|create (?:an |the )?ad|new ad|run (?:an |the )?ad|permission|access", re.I)
SAY = re.compile(r"permission|unable to|can't|cannot|couldn't|not able|failed|error|denied|isn't allowed|not allowed", re.I)
WRITES = {"meta_write", "shopify_write"}


def clean(value: Any, limit: int = 700) -> str:
    text = value if isinstance(value, str) else json.dumps(value, default=str)
    text = SECRETS.sub(lambda m: m.group(0)[:4] + "***", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[:limit] + " …"


def snippet(text: str, pattern: re.Pattern[str], width: int = 220) -> str:
    m = pattern.search(text or "")
    if not m:
        return clean(text, width * 2)
    return clean(("…" if m.start() > width else "") + text[max(0, m.start() - width) : m.end() + width], width * 3)


def walk(parts: Any, where: str = "main"):
    for p in parts or []:
        if not isinstance(p, dict):
            continue
        if p.get("type") == "tool":
            yield p, where
        elif p.get("type") == "subagent":
            yield from walk(p.get("parts"), p.get("subagent_type") or "subagent")


def brief_args(name: str, args: dict[str, Any]) -> str:
    if name == "meta_write":
        keep = {k: args.get(k) for k in ("method", "path", "summary", "params") if args.get(k) is not None}
    elif name == "shopify_write":
        keep = {k: args.get(k) for k in ("summary", "mutation", "variables") if args.get(k) is not None}
    elif name == "execute":
        keep = {"code": args.get("command") or args.get("code") or args}
    else:
        keep = args
    return clean(keep, 500)


def head(title: str) -> None:
    print(f"\n{'=' * 100}\n{title}\n{'=' * 100}")


async def meta_check(token: str, account: str | None, version: str) -> list[str]:
    out = []
    base = f"https://graph.facebook.com/{version}"
    async with httpx.AsyncClient(timeout=20) as c:
        try:
            r = await c.get(f"{base}/me", params={"fields": "id,name", "access_token": token})
            me = r.json()
            if "error" in me:
                out.append(f"token: REJECTED by Meta: {clean(me['error'].get('message'), 300)}")
                return out
            out.append(f"token belongs to: {me.get('name')} ({me.get('id')})")
            r = await c.get(f"{base}/me/permissions", params={"access_token": token, "limit": 200})
            perms = r.json().get("data", [])
            granted = sorted(p["permission"] for p in perms if p.get("status") == "granted")
            declined = sorted(p["permission"] for p in perms if p.get("status") != "granted")
            out.append(f"granted: {', '.join(granted) or '(none listed)'}")
            if declined:
                out.append(f"declined/expired: {', '.join(declined)}")
            needed = ["ads_management", "ads_read", "business_management", "pages_show_list",
                      "pages_read_engagement", "pages_manage_ads"]
            missing = [p for p in needed if p not in granted]
            out.append(f"missing for creating ads: {', '.join(missing) or 'none'}")
            if account:
                r = await c.get(
                    f"{base}/{account}",
                    params={"fields": "name,account_status,disable_reason,currency,funding_source_details",
                            "access_token": token},
                )
                acct = r.json()
                if "error" in acct:
                    out.append(f"ad account {account}: ERROR {clean(acct['error'].get('message'), 300)}")
                else:
                    status = {1: "active", 2: "disabled", 3: "unsettled", 7: "pending review", 9: "in grace period",
                              100: "pending closure", 101: "closed"}.get(acct.get("account_status"), acct.get("account_status"))
                    funding = "yes" if acct.get("funding_source_details") else "none visible"
                    out.append(f"ad account {account}: {acct.get('name')} | status={status} | "
                               f"disable_reason={acct.get('disable_reason')} | currency={acct.get('currency')} | "
                               f"payment method={funding}")
                r = await c.get(f"{base}/me/accounts", params={"fields": "name,id,tasks", "access_token": token, "limit": 50})
                pages = r.json()
                if "error" in pages:
                    out.append(f"facebook pages: ERROR {clean(pages['error'].get('message'), 300)}")
                else:
                    names = [f"{p.get('name')} [{','.join(p.get('tasks') or [])}]" for p in pages.get("data", [])]
                    out.append(f"facebook pages the token can use: {'; '.join(names) or 'NONE (an ad needs a Page)'}")
        except Exception as exc:  # noqa: BLE001
            out.append(f"check failed: {clean(str(exc), 300)}")
    return out


async def shopify_check(token: str, shop: str | None) -> list[str]:
    if not shop:
        return ["no shop domain"]
    async with httpx.AsyncClient(timeout=20) as c:
        try:
            r = await c.get(f"https://{shop}/admin/oauth/access_scopes.json", headers={"X-Shopify-Access-Token": token})
            if r.status_code != 200:
                return [f"token: Shopify answered {r.status_code}: {clean(r.text, 300)}"]
            scopes = sorted(s["handle"] for s in r.json().get("access_scopes", []))
            return [f"scopes: {', '.join(scopes)}"]
        except Exception as exc:  # noqa: BLE001
            return [f"check failed: {clean(str(exc), 300)}"]


async def main() -> None:
    s = get_settings()
    db = await asyncpg.connect(s.database_url.replace("+asyncpg", ""))
    since = datetime.now(UTC) - timedelta(days=DAYS)
    print(f"Roarr report  {datetime.now(UTC):%Y-%m-%d %H:%M} UTC  (last {DAYS} days)")

    workspaces = {
        r["id"]: r
        for r in await db.fetch(
            """select w.id, w.name, coalesce(u.email, '?') as owner
               from workspaces w
               left join lateral (select u.email from workspace_members m join users u on u.id = m.user_id
                                  where m.workspace_id = w.id order by m.created_at limit 1) u on true"""
        )
    }

    def ws(wid: Any) -> str:
        w = workspaces.get(wid)
        return f"{w['name']} <{w['owner']}>" if w else str(wid)

    head("1. ACCOUNTS")
    print(f"users: {await db.fetchval('select count(*) from users')}   workspaces: {len(workspaces)}   "
          f"conversations in period: {await db.fetchval('select count(*) from conversations where created_at > $1', since)}")

    head("2. CONNECTORS AND THEIR PERMISSIONS")
    for r in await db.fetch("select * from connector_credentials order by workspace_id, provider"):
        secrets = json.loads(r["secrets"]) if isinstance(r["secrets"], str) else (r["secrets"] or {})
        config = json.loads(r["config"]) if isinstance(r["config"], str) else (r["config"] or {})
        print(f"\n[{ws(r['workspace_id'])}] {r['provider']}: status={r['status']} config={clean(config, 200)} "
              f"updated={r['updated_at']:%Y-%m-%d}")
        token = secrets.get("access_token") or ""
        if not token:
            print("   no token stored")
            continue
        lines = (await meta_check(token, config.get("ad_account_id"), s.meta_api_version) if r["provider"] == "meta"
                 else await shopify_check(token, config.get("shop_domain")))
        for line in lines:
            print("   " + line)

    rows = await db.fetch(
        """select m.id, m.created_at, m.role, m.content, m.parts, c.id as conv, c.title, c.workspace_id
           from messages m join conversations c on c.id = m.conversation_id
           where m.created_at > $1 order by m.created_at""",
        since,
    )

    head("3. FAILED OR REFUSED PLATFORM ACTIONS (tool calls)")
    write_counts: Counter[str] = Counter()
    n = 0
    for m in rows:
        parts = json.loads(m["parts"]) if isinstance(m["parts"], str) else (m["parts"] or [])
        for part, where in walk(parts):
            name, status = part.get("name", "?"), part.get("status")
            out = part.get("output")
            text = out if isinstance(out, str) else json.dumps(out, default=str) if out is not None else ""
            if name in WRITES:
                ok = '"ok": true' in text or '"ok":true' in text
                write_counts[f"{name}: {'ok' if ok else status if status != 'done' else 'failed'}"] += 1
            interesting = name in WRITES and '"ok": true' not in text
            interesting |= status == "error"
            interesting |= name == "execute" and bool(TROUBLE.search(text))
            if not interesting:
                continue
            n += 1
            print(f"\n#{n}  {m['created_at']:%Y-%m-%d %H:%M}  [{ws(m['workspace_id'])}]  chat \"{clean(m['title'], 60)}\" ({m['conv']})")
            print(f"    tool={name} agent={where} status={status}")
            print(f"    args: {brief_args(name, part.get('args') or {})}")
            print(f"    result: {snippet(text, TROUBLE) if name == 'execute' else clean(text, 900)}")
    if not n:
        print("none")
    print(f"\nwrite tool totals: {dict(write_counts) or 'no Meta/Shopify write calls'}")

    head("4. APPROVAL DECISIONS ON CHANGES")
    for r in await db.fetch(
        """select a.created_at, a.status, a.request, a.decision, c.workspace_id, c.title from approvals a
           join conversations c on c.id = a.conversation_id
           where a.created_at > $1 and a.kind = 'approval' order by a.created_at""",
        since,
    ):
        req = json.loads(r["request"]) if isinstance(r["request"], str) else r["request"]
        dec = json.loads(r["decision"]) if isinstance(r["decision"], str) else r["decision"]
        acts = [f"{a.get('name')}: {clean((a.get('args') or {}).get('summary', ''), 120)}" for a in (req or {}).get("action_requests", [])]
        decided = [d.get("type") for d in (dec or {}).get("decisions", [])] if dec else ["(waiting)"]
        print(f"{r['created_at']:%Y-%m-%d %H:%M} [{ws(r['workspace_id'])}] {decided} {acts}")

    head("5. RUNS THAT FAILED OR WERE CANCELLED")
    for r in await db.fetch(
        """select r.created_at, r.status, r.error, r.model, c.workspace_id, c.title from runs r
           join conversations c on c.id = r.conversation_id
           where r.created_at > $1 and r.status in ('failed', 'cancelled') order by r.created_at""",
        since,
    ):
        print(f"{r['created_at']:%Y-%m-%d %H:%M} [{ws(r['workspace_id'])}] {r['status']} model={r['model']} "
              f"chat \"{clean(r['title'], 50)}\": {clean(r['error'] or '', 500)}")

    head("6. WHAT USERS ASKED (publishing / permissions)")
    asked = [m for m in rows if m["role"] == "user" and ASK.search(m["content"] or "")]
    for m in asked[-40:]:
        print(f"{m['created_at']:%Y-%m-%d %H:%M} [{ws(m['workspace_id'])}] ({m['conv']}): {snippet(m['content'], ASK, 160)}")
    if not asked:
        print("none")

    head("7. WHAT ROARR TOLD THEM (refusals / errors / permissions)")
    said = [m for m in rows if m["role"] == "assistant" and SAY.search(m["content"] or "")]
    for m in said[-40:]:
        text = snippet(m["content"], SAY, 200)
        print(f"{m['created_at']:%Y-%m-%d %H:%M} [{ws(m['workspace_id'])}] ({m['conv']}): {text}")
    if not said:
        print("none")

    await db.close()


asyncio.run(main())
