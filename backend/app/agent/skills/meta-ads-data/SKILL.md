---
name: meta-ads-data
description: Read the merchant's Meta (Facebook/Instagram) ad account (campaigns, ad sets, ads, insights, spend, ROAS) with the Marketing API from the sandbox, and change it safely with meta_write. Read this before the first Meta query in a conversation.
---

# Meta ads data

Run Python with `execute`. The `roarr` SDK calls the Meta **Graph / Marketing API** through Roarr's
proxy. Reads (GET) only; changes raise `WriteNeedsApproval`.

```python
from roarr import meta

acct = meta.ad_account()  # "act_1234567890", the connected account
meta.get(path, params)  # one page: {"data": [...], "paging": {...}} or an object
meta.get_all(path, params)  # follows pagination, returns all rows in `data`
```

## Recipes

```python
info = meta.get(acct, {"fields": "name,currency,timezone_name,account_status,amount_spent,spend_cap"})

campaigns = meta.get_all(
    f"{acct}/campaigns",
    {"fields": "id,name,status,effective_status,objective,daily_budget,lifetime_budget,start_time", "limit": 200},
)

rows = meta.get_all(
    f"{acct}/insights",
    {
        "level": "campaign",  # account | campaign | adset | ad
        "date_preset": "last_7d",  # or "time_range": {"since": "2026-10-01", "until": "2026-10-25"}
        "fields": "campaign_id,campaign_name,spend,impressions,reach,frequency,clicks,ctr,cpc,cpm,"
        "actions,action_values,purchase_roas",
        "time_increment": 1,  # daily rows; omit for one row per object
        "limit": 500,
    },
)

import pandas as pd


def action(row, key, kind="actions"):
    return sum(float(a["value"]) for a in row.get(kind, []) if a["action_type"] == key)


df = pd.DataFrame(rows)
df["spend"] = df["spend"].astype(float)
df["purchases"] = [action(r, "omni_purchase") for r in rows]
df["revenue"] = [action(r, "omni_purchase", "action_values") for r in rows]
df["roas"] = df["revenue"] / df["spend"].where(df["spend"] > 0)
```

## Rules of thumb
- All numbers come back as strings: convert before maths. `spend` is in the account currency's
  major units; **budgets** (`daily_budget`, `lifetime_budget`) are in **minor units** (cents).
- Purchases: prefer `omni_purchase`; fall back to `offsite_conversion.fb_pixel_purchase` if absent.
  ROAS = purchase value ÷ spend. Say which attribution the numbers use (Meta's default).
- `date_preset`: today, yesterday, last_7d, last_14d, last_30d, this_month, last_month, maximum.
- Breakdowns (`"breakdowns": "age,gender"` or `"publisher_platform"`) multiply rows; use only when asked.
- Frequency above ~3.5 with falling CTR suggests creative fatigue; few conversions per ad set
  (under ~50 a week) means the ad set may be stuck in learning.
- On rate-limit errors, wait and narrow the request (fewer fields, shorter range, higher level).

## Changing ads
Call the `meta_write` tool (never from the sandbox) with method, path and params, plus what the
approval card shows the merchant: a short `summary`, the `changes` (each item by its name with its
current and new value, e.g. item "Ad set 'Eid - Lahore 25-40'", field "Daily budget", before
"Rs 3,000", after "Rs 5,000"), a one-sentence `reason` with the numbers, and the `impact` on spend
or delivery. Read the current values first. The merchant approves first:
- Pause an ad, ad set or campaign: `POST "<id>"`, params `{"status": "PAUSED"}`.
- Change a daily budget to 50.00: `POST "<adset_or_campaign_id>"`, params `{"daily_budget": 5000}`.
- Create anything new with `"status": "PAUSED"`; activation is a separate change the merchant approves.
- Building a new campaign, ad set, creative or ad, using Roarr's images or videos in an ad, or
  duplicating a campaign: read the `meta-ad-creation` skill first. It has the required fields, the
  upload step and `meta.validate` (a dry run that catches errors before the approval card).
- When a write fails, read the error's `details` (Meta's `user_message` and blamed `fields`) and fix
  that; never resend the same request unchanged.
