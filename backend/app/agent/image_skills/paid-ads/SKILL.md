---
name: paid-ads
description: Single paid ad images - feed ads, Story / Reel ads, UGC-style ads and product-feature ads for Meta and similar - using e-com-world's AD3 approach (one ownable idea per ad) and its 20 ad types (benefits, hero, offer, testimonial, problem-solution, us-vs-them, launch, social proof and more). Use for any ad creative; 3-frame ad carousels and Story sequences are in `carousels`.
---

# Paid ads

Read `art-direction` first. One ad = one image that earns attention fast and drives one action. This
is e-com-world's Art Director 3.0: you invent one ownable campaign idea for this product; you don't
fill a generic template.

## 1. Pick the format and voice
| Format | Aspect | Voice |
|---|---|---|
| Paid social (feed) | 4:5 (or 1:1) | Paid |
| Story / Reel ad (single frame) | 9:16 | Paid |
| Product feature | 1:1 or 4:5 | Paid |
| UGC ad | 4:5 or 9:16 | UGC |

**Paid voice.** Invent one ownable campaign idea specifically for this product in its category. You
own the scene, lighting, styling, composition, layout, headline, typography, and whether a CTA adds
value. Keep copy concise, legible and free of unsupported claims. Avoid generic centered-product
templates, arbitrary decoration and crowded microcopy. Favour one strong focal idea and a small
amount of large, high-contrast text. Finish: photorealistic, commercially polished, coherent
lighting, clean typography, realistic materials, no watermark, no extra text, no invented logos or
claims. The logo gets deliberate scale, clear space, contrast and placement.

**UGC voice.** Invent one authentic, creator-native moment: a real person using, holding or reacting
to the product in an everyday place (home, street, gym, car), handheld phone-camera energy, natural
light. Overlays sparse and casual, never a giant headline. No studio packshot, pedestal still-life,
luxury editorial set, poster lockup or polished campaign graphic. No logo lockup or corner wordmark
(the product's own marks are enough; if the logo must appear, tiny and incidental). Never render
Shop Now / Buy Now / Order Now / Link in Bio / swipe-up buttons, chips, badges or any faux UI. Finish:
photorealistic and candid, natural handheld light, realistic skin and materials, no studio polish.

## 2. Format rules
- **Feed:** hook and product readable at thumbnail size; outer edges clear; one primary message,
  not a dense information panel. Keep copy within 6-8% of every edge.
- **Story / Reel:** keep the top 12-14% and bottom 18-20% quiet (platform UI): no essential words,
  claims or CTA there. One hook, one product or benefit, at most one compact CTA; no dense footer.
- **Product feature:** the product silhouette and one practical benefit unmistakable; proof only
  when it stays large and scannable.
- **UGC:** see the voice; overlays sparse, casual, immediately legible.

## 3. Pick the ad type
Read `references/ad-types.md`. Each of the 20 types sets the text policy, copy budget, layout,
hook, image and what can go wrong; use the one the brief names, else choose with the scoring at the
end of that file (category fit plus the real proof you have). Hard rules:
- Types that need evidence (offer, testimonial, advertorial, social proof, founder story) are only
  possible when the brief or profile supplies it, verbatim. No evidence, no such ad.
- Us vs them: our product under our column, a grey generic under "Competition" (or "Competition
  socks"); never name or show a real competitor; same criterion on each side.
- Before/after on bodies needs a current platform-policy check; product durability is fine.
- Health, supplements, weight loss, sexual wellness: leave legible room for a disclaimer, no
  medical or disease claims, label fidelity exact.
- The tick-row and caption-scale bans lift only for benefits, offer, problem-solution and us-vs-them
  (3-5 callouts of 2-6 words, each at least ~3% of canvas height).

## 4. Optional: a proven layout
When the type needs a structure (comparison, listicle, feature callouts, before/after, price tag,
seasonal banner) or the merchant asks for a specific layout, take a blueprint from
`references/ad-templates/`. Read `references/ad-layout-system.yaml` once for the zone grid, draw
order and what scored best in the 100-ad databank, then the group file:

| File | Templates |
|---|---|
| `a-problem-solution-education.yaml` | problem→solution two-line hook, annotated feature callouts, 3 reasons listicle, how it works, objection flip |
| `b-social-proof-trust.yaml` | testimonial quote overlay, star / review-count bar, press endorsement, celebrity endorsement (only a real, licensed one the merchant supplies), UGC native |
| `c-offer-conversion.yaml` | discount hero, corner offer flag, price tag / bundle value, urgency, lead-gen qualifier |
| `d-product-forward.yaml` | clean product hero, collection grid, macro texture, in-use demo, colour swatches |
| `e-lifestyle-brand.yaml` | lifestyle aspiration, founder story, typographic brand statement, value pillars |
| `f-structural-format-led.yaml` | before/after split, versus comparison, text-only statement, split panel |
| `g-occasion-seasonal.yaml` | seasonal sale, gift guide, new arrival, back in stock, award badge, quote card, benefit headline over model, flat-lay, app feature, problem-agitate-relief, free shipping, emotional gifting |

`funnel-and-golden-rules.yaml` maps templates to funnel stages. Translate a blueprint into
placement language ("in the lower third, left-aligned", "oversized product filling the middle 40%",
"the badge overlaps the top-right corner of the product") inside your own prose; never paste
`prompt_scaffold` text as is, and skip templates whose `category_fit.avoid` lists the category.

What scored best across 100 real ads: a clean product hero with one benefit line and the brand; an
offer hero with one bold number and a short urgency line (only when real); real star counts or
press; a problem→solution two-liner over a clean product. Worst: a pretty product with a vague
tagline and no message, and cluttered feature lists with weak hierarchy. Default to a medium
text-to-image ratio: a clear product plus one legible message (and a CTA when it helps).

## 5. Write it, plan it
Write the prompt per `art-direction` section 10, at the exact format. Quality bar: one finished,
campaign-ready ad with strong hierarchy, legible text, edge discipline and intentional brand
placement; product truth; an original concept. Save with `save_image_plan` (one image per ad; a few
ad ideas for the same product are a plan with several independent images, each a different type or
idea). The ad copy for Meta (primary text, headline) isn't part of the image: add it to the plan's
`notes` when the brief asks for it.
