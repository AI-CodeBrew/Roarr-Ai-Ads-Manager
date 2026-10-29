---
name: social-posts
description: Organic social images - Instagram and Facebook feed posts and Stories (including Stories built around poll, question, slider, quiz, countdown, link and other stickers) that feel native to a brand's feed rather than like ads. Use for posts, Stories and "what should we post" visuals; organic 3-card carousels are in `carousels`.
---

# Social posts and Stories

Read `art-direction` first. Organic content earns attention through visual storytelling, usefulness,
taste or product desire, without forcing a sales claim. This is e-com-world's organic voice.

## 1. The organic voice
Invent one ownable organic content idea specifically for this product in its category. It should
feel native to a brand feed rather than like paid media. You own the scene, lighting, styling,
composition, layout, headline and typography, but don't invite a sales CTA. Favour little to no
on-image copy; if you use a line, make it large and high-contrast, never small supporting microcopy.
Never render Shop Now / Buy Now / Order Now / Link in Bio / swipe-up buttons, chips, badges or any
faux UI. Avoid generic centered-product templates, arbitrary decoration and crowded microcopy.
Finish: photorealistic, polished, coherent light, clean type, realistic materials, no watermark.

If the merchant wants text restrained: short, secondary type, no dominant poster headline. If they
want none: no on-image text, headlines, labels or typography at all.

## 2. Format rules
- **Feed post (4:5, or 1:1):** a feed-native post, not a promo. 0-1 short on-image line (a headline
  or the brand / product name); the caption carries the rest. All on-image text large,
  high-contrast, phone-legible. No button CTAs, chips, badges-as-buttons, proof stacks, dense
  footers or multi-size text ladders. Keep text within 6-8% of every edge.
- **Story (9:16):** keep the top 12-14% and bottom 18-20% quiet for Story UI. One visual moment,
  minimal copy, no dense promotional footer. The subject and any line sit in the middle band.

## 3. Templates (when a structure helps)
Read `references/post-story-system.yaml` once (zones, Story safe bands, sticker bands, prompt
grammar), then pick from:
- `references/post-templates.yaml`: clean product showcase, lifestyle hero with caption band,
  styled flat-lay, detail macro, colour-block float, brand-bar 2x2 grid, bento grid, editorial
  full-bleed, UGC / social-proof (real proof only), ingredient scene, scene vignette, action moment,
  on-model.
- `references/story-templates.yaml`: safe-zone centre, Reel hook cover, carousel swipe panels, and
  frames built around one sticker: poll, question, emoji slider, quiz, countdown, link, aspirational
  link, Add Yours, reveal, reminder, rating, reaction.
- `references/category-matrix.yaml`: which templates suit each category, and the selection steps
  (surface → objective → category → one sticker → layout → prompt).

Goal → template: awareness or identity → Reel hook, lifestyle, editorial; consideration → slider,
question, poll, detail, UGC; conversion → link, countdown, clean showcase; education → quiz,
ingredient, bento. Use a template's blueprint as placement language inside your own prose; never
paste its `prompt_scaffold` as is.

## 4. Sticker Stories
A sticker Story is composed around one native Instagram sticker drawn into its band (the poll band
~30-50% from the bottom, the question box lower-centre, the slider belt ~55-65% from the top, and so
on: see `story_widget_bands`). Draw it to look real: rounded, semi-transparent frosted panel, system
sans text, in a neutral, empty state (no vote percentages, blank answer box, un-dragged slider,
unfilled stars). Countdowns and reminders only with a real date. One sticker per Story; no other
platform chrome (status bar, profile row, send bar). Keep that band free of product detail and text;
the upper composition does the persuading. A drawn sticker can't be tapped: say in the plan's
`notes` that they can place Instagram's live sticker over it, or that you can make a clean version
with the band left empty.

## 5. Plan it
Write each prompt per `art-direction` section 10. Quality bar: one finished, feed-native post with
strong hierarchy, legible text, edge discipline and intentional brand placement (logo only when it
adds value; most organic posts need none). Save with `save_image_plan`. Several posts for a week are
a plan with independent images, each a different idea and template; captions and hashtags go in the
plan's `notes` when the brief asks for them (first line is the hook, a few short lines of value,
3-8 specific hashtags on Instagram).
