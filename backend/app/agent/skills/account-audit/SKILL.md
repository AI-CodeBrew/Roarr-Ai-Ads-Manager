---
name: account-audit
description: Full Meta ads audit like Brand Manager - tracking, unit economics, account inventory, then diagnose first bottleneck and waste - and deliver one ranked summary. Use when asked to audit or review the ad account, why ads aren't working, Media Buying Mode, or during onboarding.
---

# Meta ads audit (Brand Manager style)

Goal: one honest picture of the Meta account — **what is broken first**, **what is wasting money**,
**what to fix in order** — without a wall of charts. Same shape as Brand Manager's Media Buying
Mode audit: measure → economics → inventory → diagnose → **one** summary.

You run the stages. Helpers may run individual stages if you brief them; **only you** write the
final document and the `## Ad account` / related profile sections.

## Hard rules
- **Order is fixed.** Do not skip ahead. Do not grade during inventory.
- **Stay quiet between stages.** No mid-audit essays, no "here's what I found so far". Progress
  via `write_todos` only. The merchant gets **one** reply at the end.
- **Every number from code or a cited source**, with the period. Estimates labelled.
- **No changes** on Meta or Shopify during the audit. Fixes are proposed; `meta_write` later with
  approval.
- **Budgets (recursion / Graph):** across the whole audit prefer **≤ 10** sandbox `execute` calls
  and **≤ 8** `web_fetch`. Batch pulls. Cap campaign/ad set/ad pages (see stage skills).

## Prerequisites
- Meta connected (system prompt). If not: stop, point to Connectors, offer store-only work.
- Shopify connected strongly preferred for tracking + economics. If missing, say so and continue
  with Meta-only where possible.
- Read `meta-ads-data` once before the first Meta pull. Read `shopify-data` before Shopify pulls.

## Stages (in order)

### 1. Tracking — read `/skills/tracking-audit/SKILL.md`
Run the checks. Save the verdict (`healthy` / `at risk` / `broken`, safe to scale) and the Meta vs
Shopify purchase ratio into workspace notes / your working memory. **Do not** create the Tracking
document yet if this is a full account audit — fold the verdict into the final summary; you may
still write `## Tracking` on the store profile at the end.

If tracking is **broken**, note it as the top blocker; still finish inventory + diagnose so the
merchant sees structure and waste, but lead the summary with "fix tracking first".

### 2. Economics — read `/skills/unit-economics/SKILL.md`
Get break-even and target CPA / ROAS (Meta-reported). Prefer existing `## Economics` in the store
profile if dated within 30 days. Otherwise compute (ask once for costs if needed, or estimate and
label). **Required before diagnose** — without break-even, "good ROAS" is meaningless.

### 3. Inventory — read `/skills/meta-inventory/SKILL.md`
State the account: structure, learning, creative ages, audiences, settings. **Facts only — do not
diagnose or rank fixes here.**

### 4. Diagnose — read `/skills/meta-diagnose/SKILL.md`
Use inventory + economics + tracking. Compute the **first funnel bottleneck** (deterministic helper
preferred), rank waste, and produce the ordered fix list. Still no merchant-facing essay — prepare
the payload for stage 5.

### 5. One summary (you)
1. Document with `create_document`, title **"Meta ads audit (<Mon YYYY>)"** — short:
   - Headline: first bottleneck + whether the account is above / at / below break-even.
   - Tracking one-liner (verdict + safe to scale).
   - Top **5** findings, each with the number and the period, ordered by money at stake.
   - What to do **this week** (3–5 concrete steps). Detail can live in bullets; no second audit doc.
2. Update store profile sections: `## Ad account`, and `## Tracking` / `## Economics` if you ran
   those stages fresh (formats in `/skills/onboarding/profile-template.md`).
3. Reply in chat: the same headline, the top 3 findings with numbers, and the week-1 list. Point at
   the document; don't paste it.

## Onboarding
When called from `onboarding`, still follow this pipeline. Helpers may own stages 1–4 if briefed
with stand-alone context; **you** still own stage 5 and the profile paste. Do not run a separate
free-form "account health dump" in parallel — this skill replaces that.
