---
name: onboarding
description: Full strategy onboarding for a store, the way an agency starts with a new client - basics, ad account audit, store audit, customers, competitors, unit economics, tracking, positioning, and a 90-day growth plan - and builds the store profile. Use for "get started", "audit everything", "build me a strategy", or when strategy work is asked for and the store profile is missing.
---

# Onboarding a store

Goal: in one session, understand the store the way a senior agency strategist would after a kickoff
week, write it down in the **store profile** (`/memories/store-profile.md`), and hand the merchant
a short set of documents: the audits and a 90-day plan.

This skill runs the other strategy skills. Each has its own SKILL.md: the helper or you must read
it before doing that part.

## 0. Before you start
- Check the "Store profile" note at the end of your system prompt: if the profile exists it's
  already in your context (don't read the file); if it's not built yet, start fresh. Sections
  updated in the last 30 days don't need redoing unless the merchant asks; reuse them.
- Check the connected accounts (end of your system prompt).
  - Shopify not connected: most of this depends on it. Explain, point to Connectors, and offer to
    start with competitor research only.
  - Meta not connected: skip `account-audit` and `tracking-audit`, and say so in the summary.
- Plan with `write_todos` (one item per step below) so the merchant can follow along.

## 1. Basics (you, quickly, in the sandbox)
Shop name, domain, currency, timezone, markets shipped to, category, price range, product count,
orders and revenue for the last 30 and 90 days, months of order history, and the payment mix
(`paymentGatewayNames` on orders: share of cash on delivery vs prepaid). Read `shopify-data` first.

## 2. Ask the merchant once
Use `ask_question` (one call, up to 4 questions, clickable options) for what the data can't tell you.
Pick the ones that matter for this store:
- Main goal for the next 90 days (more orders at the same profit / grow profit / launch a product / clear stock).
- Monthly ad budget range they're comfortable with.
- Product costs, if Shopify has no unit costs (ask for a typical cost as % of price).
- For cash-on-delivery stores: courier rate per order and roughly what share of orders come back.
- Competitors they watch (they can type names).
Don't block on answers you can estimate: estimate, label it as an assumption, move on.

## 3. Research in parallel (helpers)
Start these together with the `task` tool, one helper each, so they run at the same time:
`store-audit`, `customer-research`, `competitor-research`.

**Do not** start a free-form Meta dump in parallel. Meta ads follow Brand Manager order in step 4
(`account-audit` already includes tracking → economics → inventory → diagnose → one summary).

Every brief must stand alone (helpers don't see this chat). Include:
- The store basics from step 1, the merchant's answers, and the `## Economics` section if you
  have it (break-even and target numbers), so helpers don't need to look for the profile.
- "Read /skills/<name>/SKILL.md first and follow it."
- "Create the report with `create_document` as the skill describes."
- "Do NOT write /memories/store-profile.md. Return: the document's asset id, the profile section
  exactly in the skill's format, and the top 5 findings with the numbers behind them."

## 4. Then, yourself
1. `unit-economics` first if Economics is missing (costs / COD answers from step 2) — or let
   `account-audit` compute them as its economics stage.
2. `account-audit` when Meta is connected (full pipeline: tracking → economics → inventory →
   diagnose → one Meta ads audit document). Skip if Meta is not connected; say so in the summary.
3. `brand-positioning`, using what the helpers found.
4. `growth-plan` last: it uses everything above.

## 5. Write the store profile
Create `/memories/store-profile.md` with `write_file` (or change it with `edit_file` if it exists)
using `profile-template.md` in this folder: one
section per area, the helpers' sections pasted in, dates on each. Keep it under ~1,200 words:
facts and numbers, not essays. Detail lives in the documents.

## 6. Reply
Short. What you looked at, the 3 most important findings (with numbers), the plan's first two
weeks, and what you need from the merchant (open questions). The documents are already in the
asset panel; don't repeat them.

## Rules
- Every number comes from code you ran or a source you cite, with its period. Estimates are
  labelled as estimates.
- Customer data stays aggregated: no names, phone numbers, emails or addresses in documents.
- Nothing is changed on Shopify or Meta during onboarding. Fixes and launches are proposed in the
  plan and done later, each with the merchant's approval.
