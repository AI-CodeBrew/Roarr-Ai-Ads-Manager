---
name: meta-inventory
description: Snapshot the Meta ad account as facts only - campaigns, ad sets, ads, learning, creative age, audiences, settings - without grading or ranking fixes. Use as the inventory stage of account-audit, or when asked what is running in the ad account.
---

# Meta account inventory

Goal: a **factual snapshot** of what exists in the connected ad account. No verdicts, no "this is
bad", no fix list — that is `meta-diagnose`. Read `meta-ads-data` first.

## Budgets
| Thing | Cap |
|-------|-----|
| `execute` for this skill | **≤ 3** (prefer 1–2 batched scripts) |
| Campaigns listed | Active + paused with spend in window; **≤ 40** rows |
| Ad sets / ads deep-pull | Focus on entities with spend in the last 30 days; **≤ 80** ads |
| `web_fetch` | **0** unless the merchant asked about a specific Ad Library link |

## Window
Default: last **30 days** account + campaign + ad set insights; last **7 days** for creative
fatigue signals (frequency, CTR drift). Use the ad account timezone.

## Pull (batch in sandbox)
1. **Account**: `meta.get(acct, {"fields": "name,account_status,currency,timezone_name,amount_spent,balance,disable_reason,business"})` and account-level insights
   (`spend,impressions,reach,cpm,cpc,ctr,actions,action_values,purchase_roas,frequency` + omni_* where useful) for last_30d and last_7d.
2. **Campaigns**: `get_all` with `effective_status`, objective, daily/lifetime budget, bid strategy
   fields available, plus insights last_30d. Note CBO vs ad-set budgets.
3. **Ad sets** (spenders): optimization goal, billing event, bid amount/strategy, attribution_spec,
   promoted_object, learning_stage_info / `is_in_learning` if present, targeting summary (age, geo,
   advantage+ flags — **no raw customer PII**), budget.
4. **Ads / creatives** (spenders): status, created_time, creative type (image/video/carousel),
   primary text / headline length if available, spend and purchases last_7d and last_30d,
   frequency, CTR. Flag creatives older than ~14 days with continued spend (age only — do not call
   it "fatigued" here).
5. **Structure counts**: # active campaigns / ad sets / ads; how many ad sets still in learning;
   how many campaigns share the same audience/offer; duplicate ad sets if obvious from names.

## Output (for the parent audit)
Return (to the parent agent or into workspace notes), not a long merchant essay:
- Period and currency
- Account totals (spend, purchases, CPA, ROAS Meta-reported)
- Structure summary (counts + CBO vs ABO)
- Learning: how many ad sets in learning / exited
- Creative ages: count of ads with spend and age ≥ 14d
- Anything odd in settings (mixed attribution windows, optimising for non-Purchase without note)

**Do not** create a document unless the merchant asked only for inventory. In a full
`account-audit`, the parent folds this into the one summary.
