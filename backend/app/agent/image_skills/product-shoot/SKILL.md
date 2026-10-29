---
name: product-shoot
description: Product photography sets - product page (PDP) and catalog shoots, lookbooks and on-model shoots, and marketplace listing sets (white packshot first, then angles, detail, scale and infographic bases) - planned as a coverage package of complementary shots from e-com-world's 42 shot styles and 13 category packages, with one consistent model and world. Use for product photos, photoshoots, PDP images, listing images.
---

# Product shoots and marketplace listings

Read `art-direction` first. A shoot is a coverage package: a sequence of complementary shots, not a
single pick. It must read as one session: the same model and the same environment across frames,
while the camera, lens, distance, angle and pose change completely from frame to frame.

## 1. Package and count
- Read `references/category-packages.yaml`: resolve the category with its `category_aliases`, then
  take that package's `sequence` in priority order. Every `must_have` shot is in the set when the
  count allows.
- Count: the brief's count always wins (2 means the first 2 of the sequence). Otherwise the
  package's `default_count` (4-6). Never exceed the sequence; top up from `generic` if asked for more.
- Packages at a glance (hero → must-haves): apparel (full-length on model → + macro detail; always on
  a real model, never ghost-mannequin or headless), footwear (three-quarter → side profile, macro),
  beauty / skincare (front hero → texture, ingredient story), makeup (colour-block hero → texture,
  colourway grid, white packshot), fragrance (dramatic moody → reflection), jewellery (macro → scale
  reference), bags (three-quarter → macro, on model), food (front hero → texture, ingredients),
  beverage (front hero → action, ingredients), supplements (front hero → ingredients, back view),
  electronics (three-quarter → functional detail, in use), home decor (lifestyle → texture), generic
  (three-quarter → macro).
- Read the recipe for each chosen shot in `references/shot-styles.yaml`: purpose, composition,
  camera and lens, lighting, background, styling, `suggested_aspect`, and its
  `category_adaptations` for this category. The shot recipe leads the prompt; the brand fills what
  it leaves open (palette, set, grade), never flattening it into a generic house style.

## 2. The anchor frame (plan `sequence: "anchor"`)
- The first image is the anchor. Pick the first shot that puts a model in an environment
  (on-model, lifestyle / environmental, in-use, three-quarter hero) and order it first. If the
  package is product-only, the hero is the anchor and locks the surfaces, light and colour world.
- Its prompt establishes everything in full: the model (a generic adult local to the brand's market:
  apparent region, age band, hair, features, wardrobe, demeanour, modest natural posing) and the
  environment, surfaces, lighting world and colour grade, from the brand's market, audience and
  visual style.
- Every other frame opens with: "The first attached image is the model-and-environment reference:
  keep the identical model (same face, hair, build, wardrobe) and the same environment, lighting
  world and colour grade." Then: "The attached product images are the product: reproduce it with
  pixel-perfect fidelity." Then the shot's own framing, angle, lens, distance and pose. A detail or
  macro frame is a closer crop of the same model and product in the same world; a white packshot
  keeps its clean background but the same lighting character.
- A single-shot request needs no anchor (`independent`).

## 3. Marketplace listing sets (Amazon, Daraz, Noon)
Aspect 1:1. Default 5-6 images. The first is always `packshot_white` (pure white background, the
whole product, nothing else). Then marketplace-safe shots only: the angle set (front, three-quarter,
side, back, top-down), `scale_reference`, `in_use_demo`, and `infographic_base` (a clean frame with
room for a few short, true callouts). No badges, borders, watermarks or invented claims on any
listing image; check the marketplace's own image rules if the brief names one.

## 4. Words and logo
Shoot frames carry no text, except an `infographic_base` frame's short true callouts. The logo
appears only where a shot calls for a brand mark in frame (packaging or hero shots); never on a white
packshot.

## 5. Plan it
One prompt per shot, each re-pinning the product to its photos, each a distinct idea with its own
`aspect` (the shot's `suggested_aspect` unless the brief fixes one). `label` = the shot name ("Full-
length hero", "Fabric macro"). Realism: lifestyle frames may carry natural imperfections; packshots
and catalog frames stay crisp and pristine. Save with `save_image_plan` (`sequence` "anchor" for a
multi-shot shoot with a person or a shared world, else "independent").
