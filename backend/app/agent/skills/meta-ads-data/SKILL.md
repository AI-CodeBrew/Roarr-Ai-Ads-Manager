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

## Match the level they ask for

- **Account-level** ("account performance", "overall results", "how is the account doing"): pull
  insights with `"level": "account"` and report the account normally (totals, trends, scorecard).
  Do not force a per-campaign table.
- **Campaign-wise** ("per campaign", "campaign breakdown", "campaign table/results"): pull with
  `"level": "campaign"` and show **one row per campaign** using the customise columns below.
  A short account total above the table is fine for context; the main table must be campaign rows.
- Same idea for ad set / ad if they ask at that level (`"level": "adset"` / `"ad"`).

## Campaign results columns (customise set)

Use these columns when showing **campaign-wise** (or ad set / ad) results:

| Column | Source |
|---|---|
| Campaign | `campaign_name` |
| Reach | `reach` |
| Impression | `impressions` |
| 3sec | `video_view` action (3-second video views) |
| Thru Play | `video_thruplay_watched_actions` |
| CTR (Link click) | `inline_link_click_ctr` (prefer over generic `ctr`) |
| Add to cart | `omni_add_to_cart` action |
| Initiated checkout | `omni_initiated_checkout` action |
| Amount spent | `spend` |
| ROAS | purchase value ÷ spend (or `purchase_roas`) |
| CPR | cost per purchase = spend ÷ purchases |
| CPC | `cpc` (all clicks); if they ask link CPC use spend ÷ `inline_link_clicks` |
| CPM | `cpm` |

Sort by Amount spent descending unless they ask otherwise. Use the account currency. Label CPR as
"CPR" in the table; in prose you can say "cost per purchase".

## Recipes

```python
info = meta.get(acct, {"fields": "name,currency,timezone_name,account_status,amount_spent,spend_cap"})

campaigns = meta.get_all(
    f"{acct}/campaigns",
    {"fields": "id,name,status,effective_status,objective,daily_budget,lifetime_budget,start_time", "limit": 200},
)

# Pick level from what they asked: "account" | "campaign" | "adset" | "ad".
# Account-level: same fields (drop campaign_id/campaign_name); report totals normally.
# Campaign-wise: level "campaign" + shape into the customise-set table below.
rows = meta.get_all(
    f"{acct}/insights",
    {
        "level": "campaign",  # or "account" when they want account-level
        "date_preset": "last_7d",  # or "time_range": {"since": "2026-10-01", "until": "2026-10-25"}
        "fields": (
            "campaign_id,campaign_name,spend,impressions,reach,frequency,"
            "clicks,ctr,cpc,cpm,inline_link_clicks,inline_link_click_ctr,"
            "actions,action_values,purchase_roas,video_thruplay_watched_actions"
        ),
        # omit time_increment for one row per object; use 1 for daily rows
        "limit": 500,
    },
)

import pandas as pd


def action(row, key, kind="actions"):
    return sum(float(a["value"]) for a in row.get(kind) or [] if a.get("action_type") == key)


def thruplay(row):
    vals = row.get("video_thruplay_watched_actions") or []
    if isinstance(vals, list) and vals:
        return sum(float(a.get("value", 0)) for a in vals)
    return 0.0


df = pd.DataFrame(rows)
df["Amount spent"] = df["spend"].astype(float)
df["Reach"] = pd.to_numeric(df.get("reach"), errors="coerce").fillna(0)
df["Impression"] = pd.to_numeric(df.get("impressions"), errors="coerce").fillna(0)
df["3sec"] = [action(r, "video_view") for r in rows]
df["Thru Play"] = [thruplay(r) for r in rows]
df["CTR (Link click)"] = pd.to_numeric(df.get("inline_link_click_ctr"), errors="coerce")
df["Add to cart"] = [action(r, "omni_add_to_cart") for r in rows]
df["Initiated checkout"] = [action(r, "omni_initiated_checkout") for r in rows]
df["purchases"] = [action(r, "omni_purchase") or action(r, "offsite_conversion.fb_pixel_purchase") for r in rows]
df["revenue"] = [
    action(r, "omni_purchase", "action_values") or action(r, "offsite_conversion.fb_pixel_purchase", "action_values")
    for r in rows
]
df["ROAS"] = df["revenue"] / df["Amount spent"].where(df["Amount spent"] > 0)
df["CPR"] = df["Amount spent"] / df["purchases"].where(df["purchases"] > 0)
df["CPC"] = pd.to_numeric(df.get("cpc"), errors="coerce")
df["CPM"] = pd.to_numeric(df.get("cpm"), errors="coerce")

campaign_table = (
    df[
        [
            "campaign_name",
            "Reach",
            "Impression",
            "3sec",
            "Thru Play",
            "CTR (Link click)",
            "Add to cart",
            "Initiated checkout",
            "Amount spent",
            "ROAS",
            "CPR",
            "CPC",
            "CPM",
        ]
    ]
    .rename(columns={"campaign_name": "Campaign"})
    .sort_values("Amount spent", ascending=False)
)
```

Same shaping at ad set or ad level when they ask for that: change `"level"` and include `adset_name`
/ `ad_name`. One row per object at the level they asked for. If they only asked for account-level,
skip this table and keep the account summary.

## Rules of thumb
- All numbers come back as strings: convert before maths. `spend` is in the account currency's
  major units; **budgets** (`daily_budget`, `lifetime_budget`) are in **minor units** (cents).
- Purchases: prefer `omni_purchase`; fall back to `offsite_conversion.fb_pixel_purchase` if absent.
  ROAS = purchase value ÷ spend. Say which attribution the numbers use (Meta's default).
- Link engagement: use `inline_link_clicks` / `inline_link_click_ctr`, not all-click `clicks` / `ctr`,
  when reporting "CTR (Link click)".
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
