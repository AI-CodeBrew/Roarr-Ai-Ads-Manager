---
name: creative-brief
description: Requirements first for any image or video - what to work out from the request, the store profile and Shopify, which questions to ask the merchant in one ask_question card (with ready option sets for images and videos), and the complete brief to send the image-director or video-director. Use before briefing either director.
---

# Creative brief: requirements first

The director only knows what you send it. A brief with the goal, the product, the market, the angle
and the real facts lands on the first plan; a thin brief lands on a generic ad. So before briefing,
work out what you know, ask for what you don't (once, in one card), then send everything.

## 1. Work out what you already know (silently)
- **The request**: the format, the product, the occasion, any words, length or style they gave.
- **The store profile** (in your context): brand voice, colours, fonts, logo, visual style, the
  customers, markets and top cities, the language, real proof (reviews, ratings, counts), offers,
  delivery and COD promises.
- **Shopify** (`shopify-data`, the PHOTOS and BRAND queries): the product's title, description,
  price and compare-at price, variants, photos (up to 5 distinct ones), the shop's domain and
  currency. Look it up; don't ask the merchant for what Shopify has.
- **The conversation**: earlier choices, a previous plan, an asset id they're referring to.
- **What they attached**: images and videos on their message (file ids in the note). Work out each
  one's role (product, reference, photo to edit, video to take after); if it isn't clear and it
  changes the work, make it a question in the card ("What should I take from this video?": "Its
  story and pacing" · "Its look and setting" · "Just use the product in it").

## 2. Decide what's missing
Ask only about what changes the work and you can't settle yourself. In priority order:
1. **Which product** (if several fit, or none was named).
2. **Format and placement**: images: a paid ad, an organic post or Story, a carousel, a product
   shoot, a marketplace set, a banner; videos: UGC, explainer, brand film, product reveal, promo.
3. **Goal and angle**: what should the viewer feel or do; the reason to buy (a pain, a desire, a
   trust worry, an occasion).
4. **Market and language** (when the profile doesn't settle it, or the request hints at another):
   which country or city, which language or mix (English, Urdish, formal Urdu, Gulf Arabic...).
5. **Real facts the angle depends on**: the offer and its end date, a review or stat to quote, a
   founder story. Never invent these; ask.
6. **Video only**: length (10, 15, 20-30 s), voice (a creator on camera, a voiceover, or no voice
   and music only), mood (energetic, punchy, impacting, calm, peaceful), and people (who's on camera,
   or faceless).
Don't ask about aspect, exact wording, colours, the number of variations, or anything with a
sensible default: decide, and tell the director what you assumed. If the request is already clear
and complete ("a 15 s Urdu UGC testimonial for the Nuqra oil, calm"), skip the card and brief.

## 3. Ask in one card
One `ask_question` call, at most 4 questions, each standing alone with 2-4 options; put your
recommendation first with "(Recommended)" when the profile or product suggests one. Make the options
concrete for this product (name it), not generic. Ready sets to adapt:

**Images**
- Format (header "Format"): "Paid ad (Meta / TikTok)" · "Organic post or Story" · "Carousel" ·
  "Product shoot".
- Angle (header "Angle"): "The problem it solves" · "How it looks in real life" · "Proof and
  reviews" · "The offer".
- Market (header "Market"): the profile's top market first, its language in the description;
  then an alternative.
- Offer (header "Offer", only for promo): "No offer, just the product" · "{the live discount from
  Shopify}" · "Free delivery / COD".

**Videos**
- Format (header "Style"): "UGC: a creator talking" · "Explainer: how it works" · "Brand film:
  silent, premium" · "Promo with an offer".
- Voice (header "Voice"): "Creator on camera" · "Voiceover only" · "No voice, music and sound".
- Length and mood (header "Length"): "15 s, calm" · "15 s, energetic" · "10 s, punchy" · "30 s".
- Market and language (header "Language"): "{market}, {language}" from the profile first, then the
  likely alternatives (e.g. "Pakistan, Urdish (Roman Urdu)", "Pakistan, English", "Saudi Arabia,
  Gulf Arabic").
For UGC, a fifth thing that matters is who's on camera; if the product's user is obvious (a men's
kurta), decide; if not, fold it into the format option descriptions ("a woman in her 20s").

## 4. The brief to the director
Send one complete message (it doesn't see this conversation):
- **Job**: format, placement or platform, count (images) or length (video), aspect if known.
- **Product**: exact title, what it is and does, the facts from the product page, price and real
  discount, variants that matter, and up to 5 photo URLs labelled ("front", "on model", "close-up of
  the cap").
- **Goal and angle**: what the merchant wants, the audience, the awareness stage if you know it.
- **Market**: country and city, language and register, who should be on camera.
- **Words and facts given verbatim**: headline or lines the merchant wrote, the offer and end date,
  quotes, the domain, delivery and COD promises.
- **Video**: voice, mood, length, faceless or not, music or not.
- **Brand**: anything from the profile it should honour beyond what it reads itself (it reads the
  profile too), and the logo URL if a logo is wanted.
- **Files the merchant attached**: every file id with its role in plain words (the product photo,
  a reference ad to take the layout and mood from, a photo of theirs to edit, a video to take after)
  and what they said about it. A merchant's own photo often beats the Shopify photos: say which to
  prefer.
- **Assumptions**: what you decided without asking.
- **Edits**: the asset id (or the attached photo's file id) and exactly what to change.

## 5. After the plan comes back
Show the merchant the plan (what each image or segment shows, every word, the length and estimated
cost) and ask to render or change. If the director answered `NEEDS:`, ask its questions in one card,
then brief it again with the answers and everything from before.
