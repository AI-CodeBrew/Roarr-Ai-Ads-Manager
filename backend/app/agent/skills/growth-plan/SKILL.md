---
name: growth-plan
description: Build a 90-day growth plan for the store - goal and the maths behind it, budget, fixes first, campaign structure, testing roadmap, creative plan, offers and calendar, retention, KPIs and checkpoints - from the store profile. Use for "make me a plan", "how do I grow", budget planning, or as the last step of onboarding.
---

# 90-day growth plan

Goal: a plan the merchant can say yes to, where every target follows from their numbers, and
the first two weeks are concrete enough to start tomorrow.

## Inputs
- The store profile: Economics (target cost per purchase, break-even ROAS), Ad account, Store and
  funnel, Tracking, Customers, Brand, Competitors. If Economics is missing, run `unit-economics`
  first: a plan without it is guesswork. Other missing sections: plan anyway, mark the gaps.
- The goal and budget (profile Basics, or ask with `ask_question`: goal, monthly budget range,
  hard constraints like stock or cash).
- Calendar: `web_search` the market's sales events in the next 90 days (e.g. Eid, 11.11, Black
  Friday / White Friday, Ramadan, payday weekends) with dates.

## Do the maths first (sandbox, using roarr.economics where needed)
- Baseline: last 30 days orders, revenue, ad spend, cost per purchase, blended ROAS.
- Goal → orders needed → spend needed at the target cost per purchase. Compare with the budget:
  if they don't meet, say so plainly and offer the two honest options (lower goal or more budget),
  or the levers that change the maths (AOV via bundles, lower refusals, better conversion rate).
- Show it as a small table: month 1/2/3 budget, expected orders, expected profit, assumptions.

## The plan
1. **Fix first (weeks 1-2)**: tracking problems (if not "safe to scale", nothing scales until
   fixed), the top store fixes, wasted spend to cut from the account audit, economics leaks
   (e.g. refusal rate).
2. **Account structure**: a simple structure that fits the budget: few campaigns, ad sets that can
   reach ~50 purchases a week, prospecting vs retargeting split, what to keep, pause or merge.
3. **Testing roadmap (weeks 3-6)**: what to test in order (angles first, then formats, then
   offers), how many new creatives a week the budget supports, how long each test runs and the
   rule for calling a winner (spend ≥ 2-3× target cost per purchase before judging).
4. **Creative plan**: angles from the brand guide, formats, number per week, which customer
   segment each targets, what the agent can generate (images, copy) vs what needs filming (UGC).
5. **Scale (weeks 7-12)**: rules: raise budgets on ad sets beating target for 7+ days by ~20% at a
   time, duplicate winners into new audiences, keep testing a fixed share of spend (e.g. 20%).
6. **Offers and calendar**: dated list of promotions tied to the sales events, with the offer.
7. **Retention**: the flows worth setting up first (abandoned cart and order confirmation on
   WhatsApp/SMS/email, post-purchase, reorder reminder at the median repeat gap).
8. **KPIs and checkpoints**: weekly numbers to watch (spend, purchases, cost per purchase vs
   target, ROAS vs break-even, refusal rate, CTR/hook rate), and dated review points.
9. **Risks**: stock, cash flow, tracking, creative fatigue, seasonality.

## Output
1. Document with `create_document`, title "90-day growth plan (<Mon YYYY>)": a one-paragraph
   summary, the maths table, then the sections above. Weeks 1-2 as a checklist with owners
   (Roarr / merchant).
2. The `## Plan` profile section (format in `/skills/onboarding/profile-template.md`): goal,
   budget, current phase, next checkpoint date, metrics to watch.
3. Nothing is launched or changed by the plan. Each change later goes through the write tools
   with the merchant's approval.
