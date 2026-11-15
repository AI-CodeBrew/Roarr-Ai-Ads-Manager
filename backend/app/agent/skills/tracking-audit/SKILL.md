---
name: tracking-audit
description: Check that Meta tracking is healthy - pixel firing, all funnel events received, Meta purchases matching Shopify orders, Conversions API (server events), deduplication, event match quality, attribution and optimisation settings - and say whether it's safe to scale. Use when numbers look off, before scaling budgets, after site changes, or during onboarding.
---

# Tracking audit

Goal: a clear verdict, **healthy / at risk / broken**, and **safe to scale: yes / no**. If Meta
can't see purchases properly, its delivery optimises on bad data and every ROAS number is wrong,
so this comes before any budget increase. Read `meta-ads-data` and `shopify-data` first.

## Checks (sandbox)
1. **Pixels / datasets on the ad account**:
   `meta.get_all(f"{acct}/adspixels", {"fields": "id,name,last_fired_time,is_unavailable,creation_time"})`.
   No pixel, more than one active pixel, or `last_fired_time` older than a day are findings.
2. **Events received** (last 7 days):
   `meta.get(f"{pixel_id}/stats", {"aggregation": "event", "start_time": <unix>, "end_time": <unix>})`
   returns hourly buckets of `{value: event_name, count}`. Expect PageView, ViewContent,
   AddToCart, InitiateCheckout, Purchase. Missing events or sudden drops are findings.
3. **Purchases: Meta vs Shopify** (the most important check). For the last 14 days, per day:
   Purchase events (from step 2, or `omni_purchase` in account insights) vs Shopify orders placed
   (non-test, same timezone). Ratio:
   - 0.8-1.1: healthy.
   - below ~0.7: purchases missing (pixel not on the thank-you page, consent loss, no server events).
   - above ~1.2: duplicates (browser + server not deduplicated, or the pixel installed twice).
   Some gap is normal (ad blockers, iOS); a sudden change is not.
4. **Event quality** (Dataset Quality API):
   ```python
   meta.get(
       "dataset_quality",
       {
           "dataset_id": pixel_id,
           "fields": "web{event_name,event_match_quality{composite_score,match_key_feedback{identifier,coverage{percentage}}},"
           "event_coverage{percentage,goal_percentage},dedupe_key_feedback{dedupe_key,"
           "browser_events_with_dedupe_key{percentage},server_events_with_dedupe_key{percentage}},"
           "data_freshness{upload_frequency},acr{percentage}}",
       },
   )
   ```
   - Event match quality for Purchase: 6+ out of 10 is decent, 8+ is good. Low scores mean
     customer details (email, phone, name, city) aren't being sent.
   - Server events present and fresh (Conversions API active) and deduplicated with browser
     events (event_id coverage high on both). No server events at all is a finding for any store
     spending seriously.
   If this call fails (permissions or API version), say so and rely on checks 1-3.
5. **Settings**: ad sets optimising for Purchase (`promoted_object.custom_event_type`) rather
   than a shallower event without reason; consistent `attribution_spec`; purchase values sent in
   the store currency (compare Meta purchase value with Shopify revenue for the same days).
6. **How it's installed**: ask the merchant (or infer) whether the pixel comes from Shopify's
   Facebook & Instagram app, a third-party app, or theme code. Two installs = duplicates.

## Cash-on-delivery stores
Purchase fires when the order is placed, so Meta also learns from orders that are later refused.
Note the return/refusal rate from the store profile, and that sending only delivered orders back
to Meta is the long-term fix (a later Roarr feature). Don't propose hacks.

## Verdict
- **Broken**: no purchases tracked, ratio far off, pixel not firing. Not safe to scale.
- **At risk**: ratio drifting, no server events, low match quality, duplicates. Scale carefully.
- **Healthy**: ratio in range, server events deduplicated, match quality 6+.

## Budgets
Prefer **≤ 3** sandbox `execute` calls. Batch pixel + stats + quality pulls.

## Output
1. Document with `create_document`, title "Tracking audit (<Mon YYYY>)": verdict and "safe to
   scale", the Meta vs Shopify table, each finding with the fix as clear steps (most fixes are in
   Events Manager or the Shopify app settings, which the merchant does; say exactly where).
2. The `## Tracking` profile section (format in `/skills/onboarding/profile-template.md`).
3. No changes during the audit. Anything Roarr can change through the API goes via `meta_write`
   with approval.

## When called from `account-audit`
Stay quiet: do not create a separate Tracking document and do not chat findings mid-flight. Return
the verdict, safe-to-scale flag, Meta vs Shopify ratio, and match-quality notes to the parent; the
parent folds them into the one Meta ads audit summary and may write `## Tracking` at the end.
