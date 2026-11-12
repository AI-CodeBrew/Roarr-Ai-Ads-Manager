---
name: meta-ad-creation
description: Create new Meta (Facebook/Instagram) ads end to end - campaign, ad set, creative and ad - including ads that use Roarr's own images and videos, plus duplicating campaigns. Read this before creating or copying any campaign, ad set, creative or ad, and whenever a Meta write fails.
---

# Creating Meta ads

A Meta ad is four objects, created in this order, each needing the id of the one before:

1. **Campaign**: the objective, and (usually) the budget.
2. **Ad set**: who sees it, where, and what Meta optimises for.
3. **Creative**: the post itself (Page, image or video, text, link, button).
4. **Ad**: joins a creative to an ad set.

Everything new is created with `"status": "PAUSED"`. Turning it on is a separate change the merchant
approves.

## 1. Gather what you need first (sandbox reads)

```python
from roarr import meta

acct = meta.ad_account()
meta.get(acct, {"fields": "name,currency,account_status,disable_reason"})  # account_status 1 = active
meta.get_all(f"{acct}/promote_pages", {"fields": "id,name"})  # Pages this account can advertise
meta.get_all(f"{acct}/adspixels", {"fields": "id,name,last_fired_time"})  # pixel for Sales/website objectives
meta.get(page_id, {"fields": "instagram_business_account{id,username}"})  # optional Instagram identity
```

- **The Page.** Every creative needs a `page_id` from `promote_pages`. If none is listed, stop: the
  merchant must give the ad account access to their Page (Business Settings → Pages).
- **The pixel.** A Sales campaign that optimises for website purchases needs the pixel. If there's
  none, or it hasn't fired recently, say so before building.
- **The landing page.** Use the real product URL (from Shopify), never the bare store homepage, unless
  the merchant asks for it.
- **The money.** Budgets are in **minor units** of the account currency: Rs 1,500 a day is
  `"daily_budget": 150000`. Show the merchant the major units.

## 2. Use Roarr's images and videos

Creatives can't link to Roarr's files. Upload them first with **`meta_upload_creative`**, passing the
asset id, or the file id of something the merchant attached. It needs no approval, and it returns:

- **For an image:** `image_hash`.
- **For a video:** `video_id` and `thumbnail_image_hash`. If `status` isn't `ready`, Meta is still
  processing the video. Call the tool again in a minute before creating the creative.

Use the asset's **current version** (the one the merchant approved). Upload one asset per creative.

## 3. Check before you ask: `meta.validate`

Before showing the merchant an approval card for a creation, dry-run the exact same params in the
sandbox:

```python
meta.validate(f"{acct}/adsets", params)  # or campaigns / adcreatives / ads; creates nothing
```

Meta checks every field and returns `{"success": True}`, or raises with the reason and the field it
blames. Fix the request until it validates. Then call `meta_write` with the same params. This way the
merchant approves something that will work, not a guess.

Validation needs the ids of objects that already exist. So validate each step just before its own
`meta_write`: you can't validate the ad set before the campaign exists.

## 4. The requests

Pass params as a dict. Nested values (targeting, object_story_spec, promoted_object) can be dicts:
Roarr JSON-encodes them. Don't hand-build JSON strings.

### Campaign: `POST act_<id>/campaigns`

```python
{
    "name": "Floral Tea | Sales",
    "objective": "OUTCOME_SALES",
    "status": "PAUSED",
    "special_ad_categories": [],  # required; [] unless housing/credit/jobs/politics
    "daily_budget": 150000,
    "bid_strategy": "LOWEST_COST_WITHOUT_CAP",
}  # budget here = campaign budget
```

- **Objectives:** `OUTCOME_SALES`, `OUTCOME_TRAFFIC`, `OUTCOME_ENGAGEMENT`, `OUTCOME_LEADS`,
  `OUTCOME_AWARENESS`.
- **Budget at the campaign** (recommended: Meta spreads it across ad sets). Then the ad sets get **no**
  budget and **no** bid strategy.
- **Budget on each ad set instead:** leave the budget off the campaign, and add
  `"is_adset_budget_sharing_enabled": False`. Meta requires that flag on campaigns without a budget.

### Ad set: `POST act_<id>/adsets`

```python
{
    "name": "Floral Tea | Women PK 22-45",
    "campaign_id": "<campaign id>",
    "status": "PAUSED",
    "billing_event": "IMPRESSIONS",
    "optimization_goal": "OFFSITE_CONVERSIONS",  # Sales on the website
    "promoted_object": {"pixel_id": "<pixel>", "custom_event_type": "PURCHASE"},
    "destination_type": "WEBSITE",
    "targeting": {
        "geo_locations": {"countries": ["PK"]},
        "age_min": 22,
        "age_max": 45,
        "genders": [2],  # 1 = men, 2 = women; omit for all
        "targeting_automation": {"advantage_audience": 0},  # REQUIRED: 1 = let Meta expand, 0 = strict
    },
}
```

- **`targeting.targeting_automation.advantage_audience` is required.** Leaving it out is the usual
  cause of a bare "Invalid parameter" on ad sets.
  - With `1`, your ages, genders and interests become suggestions. Meta then won't accept a hard
    `age_max` below 65.
  - Use `0` when the merchant wants strict targeting.
- **Keep targeting simple.** Countries (or cities), age, gender, and at most a few interests in
  `flexible_spec`.
  - Interest ids must be real: look them up with
    `meta.get("search", {"type": "adinterest", "q": "tea"})`, never from memory.
  - Leave `location_types` out: Meta's default is right.
- **Other goals:**
  - `LINK_CLICKS` for Traffic, no promoted_object needed.
  - `POST_ENGAGEMENT` for Engagement.
  - `REACH` for Awareness.
- **Budget:** only when the campaign has none. Then `daily_budget` here, and bid_strategy if needed.

### Creative: `POST act_<id>/adcreatives`

Image ad:

```python
{
    "name": "Floral Tea - Feed 4:5",
    "object_story_spec": {
        "page_id": "<page id>",
        "link_data": {
            "link": "https://store.com/products/floral-tea",
            "message": "Primary text…",  # the main text above the ad
            "name": "Headline",  # bold line under the image
            "description": "Optional line",
            "image_hash": "<image_hash from meta_upload_creative>",
            "call_to_action": {"type": "SHOP_NOW", "value": {"link": "https://store.com/products/floral-tea"}},
        },
    },
}
```

Video ad: the thumbnail and the call to action with its link are both required:

```python
{
    "name": "Doodh Pilai - Video",
    "object_story_spec": {
        "page_id": "<page id>",
        "video_data": {
            "video_id": "<video_id>",
            "image_hash": "<thumbnail_image_hash>",  # or "image_url" of a thumbnail Meta already hosts
            "message": "Primary text…",
            "title": "Headline",
            "call_to_action": {"type": "SHOP_NOW", "value": {"link": "https://store.com/products/…"}},
        },
    },
}
```

- **Instagram identity:** `"instagram_user_id": "<instagram_business_account id>"` goes inside
  `object_story_spec`, and only when you read it from the Page. Without it, Instagram placements
  show the Page's name. If Meta blames this field, drop it.
- **Button types:** `SHOP_NOW`, `LEARN_MORE`, `ORDER_NOW`, `BUY_NOW`, `SIGN_UP`, `CONTACT_US`,
  `WHATSAPP_MESSAGE` (needs a connected WhatsApp number).
- **Video not ready:** creatives fail while a video is still processing. Wait until
  `meta_upload_creative` says `ready`.

### Ad: `POST act_<id>/ads`

```python
{
    "name": "Floral Tea - Feed 4:5",
    "adset_id": "<ad set id>",
    "creative": {"creative_id": "<creative id>"},
    "status": "PAUSED",
}
```

## 5. Duplicating

- **Copy a campaign:** `POST <campaign_id>/copies` with `{"deep_copy": True, "status_option": "PAUSED"}`.
  Meta refuses a deep copy of a campaign with many ad sets and ads. Then copy the campaign alone
  (`deep_copy: False`), and copy each ad set into it with `POST <adset_id>/copies`, passing
  `{"campaign_id": "<new campaign>", "deep_copy": True, "status_option": "PAUSED"}`.
- **New creative in a copy:** create the creative, then a new ad in the copied ad set. You can't swap
  the creative on an existing ad in place.

## 6. When a write fails

The error has a `code`, Meta's own `details` (its code and subcode, `user_title`, `user_message`, and
the `fields` it blames), and a message.

- **Read `user_message` and `fields`. Fix exactly that, validate again, and only then ask for approval.**
- **Never send the same request again unchanged.** Never ask the merchant to approve a retry you
  haven't validated.
- **Two failures on the same step:** stop. Tell the merchant in plain words what Meta objected to, and
  what you or they can do.
- **Errors the merchant has to fix.** Explain these; don't retry them:

| code | meaning | tell the merchant |
|---|---|---|
| `needs_merchant_action` (Meta 31) | Meta wants something done in Ads Manager first: accept terms or a policy, confirm payment, or finish a security check | Open Ads Manager (and Business Settings), complete whatever it's asking, then tell me to continue |
| `permission_denied` (Meta 10, 200-299) | The token can't do this | Reconnect Meta with a system-user token that has ads_management, ads_read, business_management, pages_show_list, pages_read_engagement and pages_manage_ads, and give it the Advertise role on the Page |
| `auth_failed` (Meta 190) | The token stopped working (expired, revoked, password changed) | Paste a new token on the Connectors page |
| Page missing from `promote_pages` | The ad account can't advertise for that Page | Give the ad account access to the Page in Business Settings |

## 7. Telling the merchant

- **Approval cards:** give each object by its name, and the money in major units. For example:
  `"Create ad set 'Floral Tea | Women PK 22-45' (paused)"`, impact `"No spend until you turn it on"`.
- **When it's built:** say what exists, that it's paused, and what turning it on will spend. Offer to
  turn it on as one more approval.
- **If something is left half-built** (a campaign without an ad set): say so, and offer to finish it
  or delete it.
