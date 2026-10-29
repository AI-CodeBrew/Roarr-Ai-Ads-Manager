---
name: brand-positioning
description: Define the store's positioning and messaging - target customer, core promise, value props with proof, tone of voice, claims to avoid, and a bank of ad angles and hooks - from customer research, competitors and the merchant's story. Use for positioning, messaging, brand voice, ad angles, or during onboarding before creative work.
---

# Brand positioning and messaging

Goal: one page every creative, ad and product page can follow, so the brand says the same,
believable thing everywhere, aimed at the right people, and different from competitors.

## Inputs
- Store profile: `## Customers` (who buys, their words, objections), `## Competitors` (who owns
  which promise, gaps), `## Basics` (category, price, market). If customers or competitors are
  missing, run those skills first or say the positioning is provisional.
- The store itself: home and best-seller pages (`web_fetch`), product descriptions (Shopify).
- The merchant, with `ask_question` if not known: why they started, what's genuinely different
  (ingredient, sourcing, price, service, design), anything they never want to say or claim.

## Work it out
1. **Target customer**: the core buyer in one sentence (who, situation, what they want), plus a
   secondary one if the data shows it. Base it on data and reviews, not wishful thinking.
2. **Positioning statement**: For <customer> who <need>, <brand> is the <category> that <main
   benefit>, unlike <alternative>, because <proof>.
3. **Value props (3-5)**: each a benefit in the customer's words, with a reason to believe
   (a fact, ingredient, guarantee, number of reviews, price per use). No proof → not a value prop.
4. **Differentiation**: what competitors don't or can't say (from the competitor research).
5. **Objections and answers**: the top 3-5 and the honest answer to each (feeds product pages and ads).
6. **Tone of voice**: 3 adjectives, with do / don't examples, in the language mix the customers
   actually use (e.g. English, Urdu or Roman Urdu if that's what reviews show).
7. **Claims to avoid**: anything unprovable or risky, and Meta ad policy limits: no implying
   personal attributes ("Are you overweight?"), no unrealistic health or before/after promises,
   no misleading prices. Category-specific (skincare, supplements) rules matter: be strict.
8. **Ad angle bank**: 8-12 angles across types: pain, desire/outcome, objection-busting,
   social proof, comparison (vs the alternative, not naming competitors unfairly), offer,
   founder/story, ingredient/how it works, use case/occasion. For each: the angle in one line,
   2-3 example hooks (first line or first 3 seconds), and which segment it targets.
9. **Brand kit** (every image and video the directors make uses it): the logo URL and brand colours from
   Shopify (`shopify-data`, BRAND query; a PNG or JPG logo, not SVG), the fonts the site uses
   (from the theme or the home page), and the visual style: how their own photos and site look
   (light, surfaces, colour treatment, composition habits, finish), from the home page, product
   photos and their Instagram if linked (`view_image` on a few). If there's no logo in Shopify,
   ask the merchant for one.

## Output
1. Document with `create_document`, title "Brand and messaging guide": the sections above, short
   and usable. This is a living document: later changes go through `update_document`.
2. The `## Brand` profile section (format in `/skills/onboarding/profile-template.md`): compact,
   because it's in every conversation and creative work leans on it.
