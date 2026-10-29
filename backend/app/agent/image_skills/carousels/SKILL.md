---
name: carousels
description: Three-frame sets that work together - paid sequential carousels (one campaign idea, same hero product), catalog carousels (one product per card, same look), multi-frame Story ads (hook, proof, close) and organic carousels. Covers how frames stay consistent (anchor and aesthetic modes) and how the message progresses. Use whenever several images must read as one set.
---

# Carousels and Story sequences

Read `art-direction` first, then `paid-ads` (paid sets) or `social-posts` (organic sets) for the
voice and format rules. A set is exactly 3 frames (e-com-world's renderer is built for 3; a request
for "4 products as 4 slides" is either 3 cards or separate posts). A single Story ad is one image:
`paid-ads`.

## 1. Pick the set type
| Set | Aspect | Plan `sequence` | How frames relate |
|---|---|---|---|
| Sequential carousel (paid) | 4:5 or 1:1 | `anchor` | one campaign idea around the same hero product; frame 1 is the anchor |
| Multi-frame Story ad (paid) | 9:16 | `anchor` | continuous world; frame 1 is the anchor |
| Catalog carousel (paid) | 4:5 or 1:1 | `aesthetic` | one distinct product per card; frame 1 sets the look |
| Organic carousel | 4:5 or 1:1 | `independent` | a connected set, each card attractive on its own |

## 2. The idea and the progression
- **Paid sequences:** invent one ownable campaign idea, then make all three frames feel authored as a
  set. Frame 1 hooks, frame 2 develops or proves, frame 3 closes with a commercially useful CTA when
  appropriate. Copy progresses rather than repeats; concise and truthful; no invented offers or
  claims. Each card has one job; never repeat a dense layout three times.
- **Catalog:** every card one distinct product and one clear reason to care; keep the brand system
  without turning cards into spec sheets.
- **Multi-frame Story:** reserve the top 12% and bottom 18% of every frame for Story UI; hook, proof,
  close; never dense copy in the bottom band.
- **Organic:** each card attractive on its own while progressing one simple idea; usefulness or
  visual storytelling over sales copy.
- **Variety, always:** radically different camera distances, angles, compositions and actions per
  frame (wide establishing, medium action, tight macro), while the campaign system holds. Never the
  same framing or pose twice, never one prompt with swapped nouns.
- An ad type (from `paid-ads`) can shape the set: testimonial (same quote, product and close across
  cards), listicle (one reason per card), how it works (one step per card), launch (reveal, detail,
  close), bundle or collection (a product per card).

## 3. Consistency modes (the plan's `sequence`)
The tool renders frame 1 first and attaches it to frames 2-3 as "the first attached image", ahead of
the product photos (the logo stays last). Your prompts for frames 2-3 must say how to use it:
- **anchor:** open with: "The first attached image is the anchor frame of this set: keep the
  identical person (same face, hair, build, wardrobe) and the same environment, lighting world and
  colour grade." Then change camera, lens, distance, angle and action completely. Frame 1's prompt
  establishes the person (local to the market, see `art-direction`) and the world in full; it's the
  single source of truth for who and where.
- **aesthetic (catalog):** open with: "The first attached image is the aesthetic reference for this
  set: match its typography character, colour scheme, lighting grade and brand finish only; do not
  copy its product, composition, camera or layout." Then: "The attached product images are this
  card's product; reproduce it exactly." Each card gets its own product's photos in
  `product_images`.
- **independent (organic):** no anchor; keep the three prompts related by palette, type and light.

## 4. Plan it
Write a one-line visual sequence plan (the arc of the set) into the plan's `notes`, then the three
prompts in order, each standalone and concrete: scene, framing, product placement, light, palette,
hierarchy, exact quoted words, logo placement when used, safe margins. `use_logo` only on frames
where it's intentional (often the close). Save with `save_image_plan` and the right `sequence`.
