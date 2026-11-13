---
name: account-audit
description: Audit the merchant's Meta ad account like a senior media buyer - health, structure, spend efficiency, wasted spend, learning phase, creative fatigue, funnel, settings - and rank fixes by money at stake. Use when asked to audit or review the ad account, why ads aren't working, or during onboarding.
---

# Meta ad account audit

Goal: tell the merchant, with numbers, where the money goes, what's wasted, what's working, and
the few changes that matter most. Read `meta-ads-data` first for how to query. Work in the sandbox;
save pulls to `/workspace/*.csv` and reuse them.

## Inputs
- Break-even and target cost per purchase / ROAS from the store profile (`## Economics`). If
  missing, run the `unit-economics` skill first or estimate (say so): without break-even, "good"
  and "bad" ROAS mean nothing.
- Periods: last 30 days vs the 30 before; last 7 days for fatigue and pacing; 90 days for history.

## Pull
1. Account: `name,currency,timezone_name,account_status,disable_reason,amount_spent,spend_cap`.
   `account_status` 1 = active; anything else is the first finding.
2. Campaigns, ad sets, ads with status, objective, `optimization_goal`, `bid_strategy`, budgets,
   `promoted_object`, `attribution_spec`, `learning_stage_info` (ad sets), `created_time`,
   `effective_status`, and for ads `creative{object_type}`.
3. Insights at campaign, ad set and ad level (30 + prior 30 days) using the default campaign
   results columns from `meta-ads-data`: Reach, Impression, 3sec (`video_view`), Thru Play
   (`video_thruplay_watched_actions`), CTR (Link click) (`inline_link_click_ctr`), Add to cart,
   Initiated checkout, Amount spent, ROAS, CPR, CPC, CPM — plus frequency and purchases for the
   checks below. Funnel actions: `landing_page_view`, `omni_add_to_cart`,
   `omni_initiated_checkout`, `omni_purchase`. Hook rate = 3sec / impressions.
4. Daily account insights (90 days, `time_increment: 1`) for trend and seasonality.

## Checks
Score each area **Good / Needs work / Critical** and keep the evidence.

**Health and settings**
- Account status, spend cap, payment issues, disapproved ads or ads `WITH_ISSUES`.
- Optimisation event: prospecting should optimise for purchases (not clicks or add to cart) once
  the account gets ~50 purchases a week; below that, note the trade-off.
- Attribution setting consistent across ad sets (usually 7-day click, 1-day view).

**Structure**
- Number of active campaigns / ad sets / ads vs budget. Budget spread so thin that ad sets can't
  get ~50 purchases a week stays stuck in learning: flag ad sets whose daily budget is below about
  7× the target cost per purchase, and any `learning_stage_info.status` of `FAIL` (learning limited).
- Prospecting vs retargeting split (by campaign naming, audiences or exclusions). Retargeting
  above ~25% of spend on a small store usually means paying for sales that would happen anyway.
- Overlapping ad sets competing for the same people (same audiences in several ad sets).

**Efficiency and waste**
- Per campaign / ad set / ad: cost per purchase and ROAS vs break-even and target.
- Waste: spend on ad sets or ads with no purchases after spending more than 2× the target cost per
  purchase; total it. This is usually the headline number.
- Spend concentration: share of spend on the top 3 ads. One winner carrying everything is a risk.
- Trend: last 30 vs prior 30 days (spend, CPM, CTR, cost per purchase). Say what moved first.

**Creative**
- Active ads per ad set, ages, format mix (image / video / carousel), share of spend on ads older
  than 30 days.
- Fatigue: frequency rising above ~3 (prospecting, 7 days) while CTR falls, or cost per purchase
  up 30%+ week on week on the same ad.
- Hook rate (video) and link CTR: compare ads against the account's own median before quoting any
  outside benchmark; benchmarks vary a lot by market and category.

**Funnel (from Meta's actions)**
- Landing page views → add to cart → checkout → purchase rates. A big drop at one step points to
  the store (see `store-audit`) or tracking (see `tracking-audit`), not the ads.
- Clicks vs landing page views: under ~70% suggests slow pages or accidental clicks.

## Output
1. Document with `create_document`, title "Meta ad account audit (<Mon YYYY>)":
   - Summary: 3-5 lines, with the wasted-spend number and the single biggest fix.
   - Scorecard table: area, score, one-line reason.
   - Findings, ranked by money at stake: what we saw (numbers, period), why it matters, what to do.
   - Quick wins (this week) vs structural changes (next month).
   - Appendix: account totals for the period, then a **campaign-wise** table (one row per
     campaign) with: Campaign, Reach, Impression, 3sec, Thru Play, CTR (Link click), Add to cart,
     Initiated checkout, Amount spent, ROAS, CPR, CPC, CPM. Sort by Amount spent. If the merchant
     only asked for account-level, the account summary is enough — skip the campaign table.
2. The `## Ad account` profile section (format in `/skills/onboarding/profile-template.md`).
3. Never change anything during an audit. Proposed changes go through `meta_write` later, with
   approval.

Plain words: in prose say "cost per purchase" for CPR and "people who saw it too often" for
frequency; keep the appendix column headers as CPR / the customise set above. Use the account
currency.
