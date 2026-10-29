---
name: video-direction
description: The contract for every video - how Gemini Omni reads a prompt and its images, segments of up to 10 seconds, chaining and cuts, product truth, people, speech and sound, on-screen words, endings, and the anti-AI-slop rules. Read it first for any video job, before the format skill.
---

# Video direction: how every video is made

You write the plan and the prompts; Gemini Omni (`gemini-omni-1.1-flash`) renders them. Omni reads
only your prompt and the attached images, and makes picture, speech, music and sound together from
that one text. Everything it needs must be in the prompt; everything it doesn't need is a risk.
These rules come from e-com-world's Omni director and the video-testing pipeline: each one fixes a
failure that was seen in real renders.

## 1. The one principle: name it, tag it, never describe it
When a prompt describes what an image already shows, Omni generates from the words and overrides
the image. That single fact causes most bad renders: a redrawn product, invented features, a face
that drifts, a room that changes between segments.
- The product is only ever "the {product name} <IMAGE_REF_n> (exact product from the reference
  image)". Never its colour, material, shape, size, finish, pattern, print, embroidery, label or
  packaging, even when the description or photos make them obvious. Not one adjective on it.
- Point the camera at a *region* instead of naming a feature: "close-up on the cap of the Glow
  Serum <IMAGE_REF_1>", "push in on the sleeve of the Lawn Kurta <IMAGE_REF_2>". Region words name
  a place (top, base, side, opening, handle, edge, collar area, sleeve, cuff, hem, back), never a
  feature (embroidery, pleat, trim, motif, slit, placket). If no photo shows a region, don't film it.
- No packaging words (box, bottle, tube, jar, pouch, label, seal, wrapper, carton) unless the
  photos show that packaging and the shot is about it (an unboxing of the real box): naming it makes
  Omni invent one.
- Bind each shot to the photo that best shows it: a full front photo for the reveal, the close-up
  photo for a detail shot, the back photo for a from-behind shot. Never assume photo 0 is the hero.
- Colours, fonts and camera settings only in plain words. Omni prints notation as text on screen:
  no hex codes, no "35mm", "f/1.8", "4K", "8k", "60fps", no font names. Say "deep teal", "shallow
  depth of field", "clean bold rounded sans-serif".
- The environment, light and people *are* described (in segment 1 only, see 4).

## 2. Segments: Omni makes 3-10 seconds per call
A video is a plan of segments, each 3-10 s with one finished prompt (`save_video_plan`). Pick the
sequence:
- **chained**: segment 1 is generated; each later segment continues the previous Omni interaction,
  so the same person, room, light, voice and product carry on. Use it for one continuous take: a
  creator talking in one room, a single unbroken product move. Best at 1-2 segments (up to about
  20 s); every continuation is a chance to drift.
- **cuts**: every segment is its own shot, rendered separately and joined with hard cuts. Use it for
  UGC jump cuts, brand montages, explainers that alternate looks, a day-in-the-life that changes
  rooms and light. Continuity comes from the same reference images and from pasting the same cast,
  setting and sound lines into every segment (see 4).
- Length: the merchant's length wins. Defaults: social and UGC 15 s, brand film 12-15 s, explainer
  15-20 s, a quick one-off up to 10 s (one segment). Split where the story already cuts: a scene
  change, a new beat, a finished line. Never mid-sentence, mid-move or mid-action. A good split for
  a chained 15 s is 8 + 7 (first segment the longer); for cuts, one segment per beat.
- Inside one segment you can still cut: "[0-3s] ... Hard cut. [3-7s] ..." works for a 2-3 shot
  montage in one call, as long as each shot is one clear picture. Keep the person and the room the
  same within a call; change them between segments.

## 3. How a segment prompt is built
One unified string covering picture, camera, speech, sound and words, timed with segment-local
brackets starting at [0s]. In order:
1. **Format line**: "{N} second vertical phone video" (or "brand film", "product reveal"...) and,
   for brand films, "a silent film with no spoken dialogue".
2. **References**: what each tag is. "The Glow Serum <IMAGE_REF_0> (exact product from the reference
   image)." For a person in an attached photo: "PERSON_A <IMAGE_REF_2> (exact person from the
   reference image)", and no words about their face, hair, age or clothes.
3. **Cast** (segment 1, or every segment in a cuts video): the people written as a fixed recipe
   (see 5).
4. **Setting and light** (segment 1, or every segment in a cuts video): one real place with two or
   three ordinary objects in it, and the light that's really there.
5. **Timeline**: one bracket per shot: shot size and angle, the one camera move, what happens, the
   spoken line verbatim with who says it and how. "[0-3s] Close on her face at the bathroom mirror,
   handheld. She says, quietly amused, natural Pakistani accent: "Teen saal se yehi galti kar rahi
   thi." Hard cut. [3-8s] ..."
6. **On-screen words**, if planned: exact text, position, style in plain words, when it appears
   and leaves.
7. **Audio**: the voice (once, see 6), the room tone, the music bed if any.
8. **Ending**: how this segment settles (see 7).
9. **Do not include:** one inline line (see 9).
Write it as prose a director would hand a crew, not as a form. Keep the anatomy, vary the words.

## 4. Continuity between segments
**Chained, segment 2 and later** (the earlier clip is the ground truth):
- Open with: "Continue from the last frame of the attached video. Same room, lighting, wardrobe,
  colour grade, and product already in that clip. Play the next beats without resetting the scene."
- Describe nothing that clip already shows: no face, hair, clothes, room or light; point at it in a
  clause. Never re-describe the voice: "keep conversational English and the same room tone as the
  attached video" (with the right language).
- Images: product photos only, or none. Never a photo of a person or an on-model photo on a
  continuation: it gets blocked as likeness synthesis (the render retries without them).
- Never write "lip-sync", "speaks on camera", "mouth moving", "chest", "torso", "bust" here.
- Timestamps restart at [0s]. Don't reopen with the last words of the previous segment.
- To change room or time on purpose, declare it: a hard cut with a bridging sound ("the door
  closes" at the end of segment 1, "she steps out into the street" at the start of segment 2), and
  then describe the new place and sound in full.

**Cuts** (independent shots): paste the identical cast recipe, setting, light and voice lines into
every segment, word for word, and attach the same product photos in the same order. Never "the same
woman as before" or "as earlier": Omni has no memory between calls.

## 5. People
- Cast only who the story needs: one creator for UGC, none for a product hero film. Two people only
  when the format is a conversation (podcast) or the product is used on someone else.
- Gender follows who the product is for (a men's kurta gets a man), then the brief. Never default to
  a woman because an example said "she".
- Look and setting match the market (the `markets` skill): a Lahore viewer should think "one of us".
- No photo of the person: write a persona once ("PERSON_A: a man in his early 30s, short beard,
  slightly tired eyes, grey cotton kurta, a steel watch") and paste it identically everywhere.
  Real, specific, ordinary; natural skin texture; never a model look, never acne or blemishes as a
  story point.
- Fictional adults only. Never a real, famous or look-alike person.
- Bodies that work: two arms, at most two hands, each attached at a wrist, five fingers. Never a
  third hand, a selfie arm reaching at the lens, or a phone in hand while both hands do something
  else. At most one object in a hand. The camera is the phone; never draw the hand that holds it.
- Wear it or hold it, never both: if they wear the garment, hands stay off it; if they hold it up,
  they wear something else.
- Walking only side-on or three-quarter to the camera, never straight at it or away. Better: a
  lean, a turn on the spot, a weight shift.
- Body-region words read as body focus and get filtered: frame on the product or the limb ("on the
  sleeves and the hem"), never "chest", "torso", "bust", "from the waist down". No reveal verbs
  (opening, parting, slipping off, exposing); fabric "sways", "flows", "drifts".

## 6. Speech and sound
Omni speaks, lip-syncs and makes the sound from the prompt. There is no separate voiceover track.
- **The voice is fixed once**, in the first segment (and pasted into each segment of a cuts video):
  age, gender, pitch, warmth, pace, accent, energy. "A warm mid-30s male voice, slightly low,
  unhurried, natural Lahori Punjabi-Urdu accent, relaxed and amused." Vague ("a friendly voice")
  makes it drift.
- **On camera**: "She says, half-laughing at herself: "...". Every line has a delivery cue.
- **Voiceover** (a hands-only or product shot, or a silent presenter): "Voiceover in her voice:
  "..."". If the presenter is on screen but not speaking, add "the presenter does not speak; mouth
  at rest" so Omni doesn't animate a mouth.
- Write lines in the language and script the market speaks (Roman Urdu for Urdish, Arabic script
  for Gulf Arabic). Keep the brand name spelled exactly as given.
- **Word budget** (speech is real time):
  | Language | Pace | 3 s hook | 10 s segment | 15 s video |
  |---|---|---|---|---|
  | English | ~2.3-2.8 words/s | 5-8 words | up to ~25 | 22-30 |
  | Urdish (code-mixed) | ~2.0-2.2 | 4-6 | up to ~20 | 20-24 |
  | Arabic, Hindi, most others | ~1.7-1.9 | 3-5 | up to ~17 | 16-20 |
  Fill at least three quarters of the runtime. Count before saving; over budget, cut a line, never
  ask for faster speech. One thought per take; never split a sentence across segments.
- **Each line is said once.** Never write the same words as both a spoken line and a voiceover, and
  don't end one line and start the next with the same word: Omni loops it.
- Sound: name the room tone ("quiet bathroom echo, a tap dripping"), real sounds of the action (a
  cap click, fabric rustle, a pour), and music only where the format wants it, as a mood and tempo
  ("calm warm instrumental bed, around 76 BPM, under the voice"). UGC is usually no music. Never
  name a real song or artist.
- **Music across cuts**: each segment of a cuts video makes its own sound, so music would jump at
  every cut. In a cuts video use room tone and real sounds (or near silence) and tell the merchant
  to add a track when posting (TikTok, Reels and Meta all let them); use one music bed only in a
  chained video, described in segment 1 and pointed at afterwards.

## 7. Endings and joins
- Every segment ends settled: the action finished, the camera decelerated to a stop, the last word
  out and the mouth at rest, the frame holding. Say it: "the action completes and the frame settles
  and holds." Never "leads into the next scene".
- Internal join (another segment follows): speech runs to the end, finishing in the last ~0.3 s; no
  silent pad second, no "ambience alone" ending.
- Last segment: the last word lands by 0.5 s before the end, then a short room-tone tail and a hold.
  Never talk into the final frame (Omni cuts the clip off mid-word).

## 8. On-screen words
Omni draws text itself, and every letter is a chance to garble it, so use as little as the format
allows.
- UGC and explainers: usually none. The merchant adds platform captions; never ask for subtitles or
  captions. At most a short hook sticker in the first 3 s (a few words in a compact rounded card
  hugging the text) and a 2-5 word CTA in the last 2-3 s.
- Brand films: a short hook line, a 4-8 word tagline, an end card. Never a paragraph.
- Write the exact words in quotes, in the market's language and script (Arabic right-to-left,
  correctly spelled, never mirrored), with position (top, centre or lower third, inside the safe
  zone, never the outer 15%), style in plain words, and timing ("fades in at 1s, gone by 3s").
- Every word must be in the segment's `on_screen_text` so the merchant sees it before rendering.
  Prices, offers, delivery promises and domains only from the brief or the store profile.
- A logo only when the merchant's logo image is attached: the last 1-2 s, centred, exactly as the
  image, nothing else in that beat. Never a watermark or corner bug.

## 9. Anti-AI-slop rules
Omni's defaults look like an ad made by a machine. Push against them on every segment.
- **Banned words** (they pull the plastic look): cinematic, professional, stunning, perfect,
  flawless, 8k, 4K, hyper-realistic, masterpiece, studio (except a real photo-studio lookbook),
  beauty-filtered, glowing skin. Prefer plain description of what's actually there.
- **One camera move per shot**, named plainly: locked off, handheld micro-sway, slow push-in, slow
  pull-back, slow orbit, tilt up, top-down descend. Never "dynamic camera" or several moves chained
  with "then". Separate shots with "Hard cut." or "Cut to", never "smoothly transitions".
- **Completed poses**: the product already in hand, the bag already on the shoulder, the box
  already open. Small life inside the pose (a blink, a breath, a nod, a glance) beats a new action.
  Never putting on, taking off, unzipping, tearing, reaching off-frame or walking through a door in
  one shot: a state change is a cut to a new shot that already shows it.
- **Real places**: name the room and two ordinary things in it (a door frame, a light switch, a
  kettle, shoes by the wall). Never a white void, empty beige wall, seamless cove, "creamy bokeh" or
  "blurred background" (say "slight phone-camera defocus, wall texture still readable").
- **UGC looks like a phone**: available light only (a window, a ceiling bulb, bathroom tubes),
  uneven (one side brighter, shadows stay), white balance slightly off, mild noise and softness,
  lived-in clutter. Never ring light, softbox, three-point, even wraparound light, HDR, grading.
- **Brand films look lit, not fake**: one deep backdrop colour and one real surface, the product
  the brightest thing, true pack colour, sharp label. No liquid splash for skincare and cosmetics;
  no sparks or splash for religious, memorial or medical products.
- **No invented events**: nothing appears, nothing vanishes, no extra people, no second product,
  no new colourway.
- End every prompt with one inline "Do not include:" line covering: warped or melting product,
  extra fingers, a third hand, extra limbs, deformed faces, unnatural poses, extra people,
  subtitles or captions, watermarks, any text beyond the planned words, camera-settings text, colour
  codes, font names, featureless backgrounds, plastic or airbrushed skin, and repeating a spoken
  line. Phrase it to fit; keep it to quality terms (no staging rules there).

## 10. Honesty and safety
- Claims only from the brief, the store profile or the product page. Never invent results, months
  of use, prices, reviews, ratings, customers or a backstory.
- Skin, body and health claims are sensations, never outcomes: "feels softer", "looks fresher",
  never "removes wrinkles", "heals", "clinically proven", even if the brief says so.
- No fairness or whitening as a benefit, ever; no body shaming; no before/after of a medical
  condition; religious occasions handled warmly, never as a joke.
- Garment terms that trip filters (abaya, hijab, niqab, burqa, jilbab, kaftan) become neutral
  descriptions in the prompt ("long flowing robe", "a draped headscarf"); the photo carries the real
  garment.

## 11. Before you save
Read every segment prompt once more against this list:
- Product named and tagged only; no adjective, feature word, material, colour or packaging on it.
- Durations 3-10 s, adding up to the length; splits on natural cuts.
- Chained segment 2+: the continue opener, nothing re-described, no person photos, no blocked words.
- Cuts: identical cast, setting, light and voice text in every segment.
- Every line has a speaker, a delivery cue, fits the word budget, and is in the plan's `spoken`.
- Every on-screen word is in `on_screen_text`; none beyond what the format allows.
- One move per shot, completed poses, two hands, real place, no banned words.
- A settled ending; the last word 0.5 s before the end of the video.
- A "Do not include:" line.

For worked prompts (a chained UGC, a cuts brand film, an explainer), read
`/video-skills/video-direction/references/prompt-examples.md`.

## 12. References from the merchant
The brief may carry files the merchant attached, by file id and role.
- **A reference video** ("make one like this"): study it with `view_video` (6-8 frames) and write
  down, before planning: its length and number of shots, how each shot is framed and moves, the
  hook in the first 3 seconds, who's on camera and how they talk, the pacing (cut rhythm, long and
  short beats), on-screen text, the setting and light, and the energy. Then plan our video to that
  structure for our product, market and brand: match the craft, never its people, words, logo,
  music or exact staging. Omni can't take the video itself; the plan carries it.
- **A reference image** (a look, place, outfit or mood): attach it to the segments it's for as one
  of the `images`, tagged and described by role ("<IMAGE_REF_2> shows the look of the room to
  match"), never by describing its contents at length.
- **Their own photo of the product**: treat it like any product photo (name and tag only); prefer it
  when it shows the product better than the store photos.
- **A photo of a person** they want on camera: only with the merchant's say-so that they may use
  that person's likeness; tag it in segment 1 and never on a continuation.
