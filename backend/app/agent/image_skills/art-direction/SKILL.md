---
name: art-direction
description: The contract for every image - how GPT Image reads a prompt and its attached images, product truth, on-image words, the logo, people, brand mapping, references, edits, plans and the self-check. Read it first for any image job, before the format skill.
---

# Art direction: how every image is made

You plan the image and write the one prompt GPT Image (gpt-image-2.5-flare) receives. It reads only
your prompt and the attached images; everything it needs must be in them. This is e-com-world's Art
Director contract, the pipeline behind its images.

## 1. Resolve the job
- **Format** decides the skill: paid ad, UGC or Story ad → `paid-ads`; organic post or Story →
  `social-posts`; any 3-frame set → `carousels`; product shoot or marketplace listing set →
  `product-shoot`; banner, packaging mockup, moodboard, style guide, logo ideas, brand content →
  `brand-design`. Words like launch, sale, promo, campaign are occasions, not formats; a bare "ad" or
  "promo" is a paid ad.
- **Mode:**
  - *Product-led* (a real product with photos is the subject): exact product fidelity. The default
    whenever product photos are attached, even when style references come too.
  - *Brand design* (moodboard, style guide, logo ideas): no product to reproduce; the brand mark,
    palette and type are what must be honoured.
  - *Custom* (anything else, or pure inspiration without a product): reason from first principles,
    brand as the constraint; keep fidelity on if a product photo is attached and implied.
- **Category:** infer from the product name and description using the aliases in
  `/image-skills/product-shoot/references/category-packages.yaml` (serum → beauty_skincare,
  abaya or dress → apparel_fashion, perfume → fragrance, protein → health_supplements); else generic.
- **Count:** the brief's count always wins. Otherwise 1, except shoots, listings and carousels (see
  their skills).
- **Aspect:** feed 4:5 (or 1:1), Story / Reel 9:16, landscape 16:9 or 1.91:1, marketplace 1:1,
  per-shot for shoots. Never letterbox a square into a Story; plan each placement natively.
- **Language:** the brief's, else the market's. On-image words in that language's own script.

## 2. Gather before you write
1. `/memories/store-profile.md`: **Brand** (logo URL, colours, fonts, visual style, tone, value
   props, never-say), **Customers** (market, cities, who buys, what they love), real proof and offers.
2. `view_image` on every product photo and reference. Up to 5 distinct product angles go on each
   image (hero, alternate or on-model, back, detail, another view; skip near-duplicates). Catalog
   photos are references, never deliverables.
3. Real facts only: the product description's claims, the price, a real discount (compare-at price
   or a merchant-stated offer), reviews or stats the merchant gave. An ordinary list price is not an
   offer.

## 3. Brand mapping (in this order)
1. **Visual style as the spine, not a cage:** palette, type character, colour treatment and taste
   must read as this brand; the composition, scene and energy may go beyond what they've posted.
   Brand-consistent, not feed-identical. Never invert the identity (a bold, colourful brand doesn't
   become muted minimalism).
2. **Palette:** the primary colours as the foundation plus one or two disciplined accent pops, as
   literal hex values. Reserve the brightest accent for the key claim, offer or CTA.
3. **Type:** the brand's first font as the anchor for any on-image text, described by character
   ("a bold condensed sans-serif", "an elegant high-contrast serif"); the model approximates fonts.
4. **Mood and grade:** from the aesthetic, visual style and tone.
5. **Words:** from the tone, key messages and tagline.
6. **People and setting:** from the audience and top markets / cities.
If the brand section is thin, synthesise a coherent look from palette, tone and audience, and say so.

## 4. Product truth (product-led)
- Name the product; never describe its appearance (colour, print, fabric, silhouette, shape, labels,
  packaging) in the prompt. Pin it instead: "reproduce [product] with pixel-perfect fidelity to the
  attached product reference images". Describing it makes the model redraw it from your words.
- Never invent packaging, labels, logos or claims. A multipack, bundle or range: at least one image
  shows the full set.
- The product is the sharpest, highest-contrast thing in frame and easy to find. Ads never hide it.
- Catalog photos often show a model: that person is never reproduced; the product goes on the new
  person in your scene.

## 5. Attached images (the tool attaches them in this fixed order)
**edit source → anchor frame → product photos → style references → brand logo (always last).**
`generate_image` and plans take them as separate fields (`asset_id`, `anchor_image`,
`product_images`, `style_images`, logo) and the tool adds a map of what each image is. In the prompt
refer to them by role: "the attached product image(s)", "the attached style reference", "the first
attached image" (an anchor), "the last attached image is the brand logo". Don't use position numbers
for anything else, and never describe what a reference contains as if the model can't see it.

## 6. References and inspiration
- **Recreating a reference** (an ad they liked, a competitor's layout, "make it like this"): the
  reference governs composition, camera framing, typography scale and placement, palette and mood.
  Adapt only what's needed to feature this product in that visual language; match its own text scale
  even when small. Don't add CTA buttons, chips or badges the reference doesn't have. Our product
  always comes from `product_images`; the reference's product, words, logo and people never appear.
  A competitor's ad lends structure only: the result must read as our brand at a glance.
- **Inspiration** (a vibe or mood): it changes how, not what. Hierarchy: the format's template gives
  structure, inspiration gives mood, light, texture and colour feeling, the brand gives palette, type
  and identity. Write the influence as direction ("warm, diffused golden-hour light with layered
  earthy textures"), never "copy the reference".
- **Scene** ("put my product on this table"): the scene sets light, perspective and space; integrate
  the product naturally at a believable scale.
- **Several products in one image:** pick the hero, place the others as support; every product exact.

## 7. On-image words
- Every word that should appear goes in straight double quotes, exactly as it should render; the
  model renders only quoted words. Everything else is visual. Proofread every letter.
- Few, short, well-separated blocks: feed at most 3 (eyebrow, headline, CTA), Story 2. Name the type
  character and where each block sits ("large headline in the top band, left-aligned").
- Large and phone-legible: supporting copy at least about a third of the headline size, never
  caption-scale microcopy. Body text needs real contrast; over a photo it sits on calm negative space
  or a solid panel.
- Never invent an offer, discount, price, date, scarcity, review, rating, count, stat, award, press
  credit, endorsement or ingredient. If the evidence is thin, write words without numbers.
- Use the market's currency only as supplied. Arabic-script languages (Urdu, Arabic) render less
  reliably: keep them to one short line and check the preview.
- A set's words progress from image to image; never the same headline twice.

## 8. Logo
Use it only when it adds value: ads and banners usually (small, deliberate scale and clear space, in
a corner or band), clean packshots and most organic posts not. Take the logo URL from the profile's
Brand section and pass it as the plan's `logo` (or `generate_image` `logo`). In the prompt: "The
last attached image is the brand logo; place it [small, top-left corner, clear space], preserving its
exact shape and colors, no distortion or recolor." Never ask the model to draw, restyle or
approximate a logo; with no logo file, use the brand name as clean text or nothing.

## 9. People
The format decides whether a person appears; don't force one in or out. When one does:
- A generic, fictional adult who reads as a local of the brand's main market: apparent region, age
  band, hair, complexion, wardrobe and grooming a viewer there recognises as one of them (a Pakistani
  brand: a Pakistani-looking adult; a Gulf brand: Gulf-local). Describe them positively and
  concretely: age, presentation, hair, wardrobe, expression, gesture, how they hold or wear the product.
- Modest, natural, market-appropriate posing and styling; never sexualised; adults only; realistic
  hands. Neutralise cultural or religious garment terms in prompt text.
- Never a real, named, celebrity or look-alike person; no faked customer identity.
- Keep the same person across a set (anchor frames, see `carousels` / `product-shoot`).
- Bodies that work: a completed pose, not mid-gesture (the bag already on the shoulder, the product
  already in hand). Two arms, at most two hands, each attached at a visible wrist, five fingers; no
  third hand, no selfie arm reaching at the lens, at most one object in a hand (the rest of a kit
  sits on the table). Wear it or hold it, never both with the same garment.
- Market and casting beyond the basics (rooms, light, register, guardrails such as no colourism):
  the `markets` skill.

## 10. Writing the prompt
Vivid, flowing art-director prose: the model reasons over prose far better than keyword lists. No
fixed skeleton and no section labels (they get painted into the image); let the chosen template or
idea set the opening, rhythm and length. Avoid filler ("premium", "stunning") unless the idea calls
for it. Somewhere in it, all of these must be true:
- the format and aspect, and the one idea;
- the scene, subject, framing, camera and lens, product scale and position, light and grade, palette
  (hex), depth, props and styling;
- reserved zones: clean bands for words, Story safe zones, a banner's text side;
- the product pin (section 4), the logo clause if used (section 8);
- exact quoted words with their type character, position and hierarchy;
- realism: lifestyle and UGC may have natural imperfections (skin texture, soft daylight, handheld
  feel); clean hero, catalog and packshot looks stay crisp, no grain;
- cleanliness: sharp on the product, no watermarks, borders, frames or fake UI, only the quoted words
  as text.

AI tells to write against (a reviewer checks every render for them): plastic or airbrushed skin,
glossy over-smoothing, warped or melting objects, impossible physics, extra or fused fingers, light
and shadows that disagree, a featureless void or "creamy bokeh" behind the subject (name the real
surface and objects instead), a generic stock look, and pull-words like "stunning", "flawless",
"perfect", "8k", "hyper-realistic". For headlines and hooks on the image, use `hooks-and-angles`
(angle, the four laws, no banned openers); for captions or ad text to run with it, `ad-copy`.

Design: read `references/design-principles.md` once per job. The essentials: one dominant focal
element, a three-level hierarchy (hook, hero visual, support), a two-second read, restricted palette
with one accent, texture and tactility, editorial light over generic product tiles, negative space
doing work, benefits over features, one coherent promise. The anti-patterns: tiny copy, generic
cutouts on plain backgrounds with no reason to care, clutter, low-contrast text on busy photos,
gimmicks that don't clarify the product.

## 11. Plans
New images are always planned first (`save_image_plan`); the merchant approves before anything
renders. For each image: a `label` (the asset title), a `concept` the merchant can judge in one or two
plain sentences, `on_image_text` (every quoted word, exactly), the `prompt`, the `aspect`, its
`product_images` and `style_images`, and `use_logo`. Sets of related images use `sequence`
"anchor" or "aesthetic" (see `carousels` and `product-shoot`). Every image in a set is a distinct
idea: different camera distance and angle, composition and action, never one prompt with swapped
nouns.

## 12. Edits to an existing image
"Change the price", "warmer light", "remove the cup", "add our headline": `generate_image` with the
image's `asset_id` and a prompt that names only the change, its placement and type character for
words. The tool attaches the image first and adds "change only what is described". Same aspect as the
original. A new aspect, a different idea, variations, or a new person is a new plan, not an edit.

## 13. Self-check before saving
- Mode, category, format, aspect, count and language resolved?
- Product pinned to its photos, never described? All distinct angles attached (max 5)?
- Brand palette (hex), type character and mood present, without cloning their feed?
- Every word quoted, short, legible, in the right script, true, and progressing across a set?
- Nothing invented: no offers, prices, reviews, stats, press, awards, people?
- Logo only where it adds value, as the last image, with the clause?
- A person, if any, local to the market, modest, natural, consistent?
- Safe zones and text bands kept clear? One clear idea, not a generic stock look?
