# Creating a style

A style is a folder that describes a look in general, independent of any subject. Many
projects can use it: `create_project` copies it, without `references/` and `samples/`.

```
my_style/
  prompt.md            style paragraph sent with every request
  config.json          every setting:
                       "model", "quality", "max_reference_images", "reference_order",
                       "width", "height", "normalization", "no_text", "bg_removal",
                       "weak_color", "strong_color",
                       "scene_thresholds": {...}, "reference_thresholds": {...},
                       "scene_attempts", "reference_attempts"
  reference.png        one image that shows the style
  references/          candidate images found for the style; the tools do not read it
  samples/             test images from draw_style_sample, saved versions and the log
```

`create_style` writes it all and validates it. Edit `config.json` by hand afterwards if
needed; `get_style` checks it.

`list_styles` shows the ready-made styles. `create_project` takes one by name, so check
there first.

## Steps

The goal is a style whose images look drawn by a person. Steps 1 to 8 give a first version;
the improvement loop in step 9 is where most of the quality comes from.

1. **Find out what the images are for, and choose the output settings from that**: size,
   normalization, text and background removal. See "Choosing the output settings" below. If the
   use is not completely clear, or you are not sure about a setting, ask the user before going on.
   Decide this before anything else, because it shapes the reference, the style paragraph and
   every sample.
2. **Find references.** If the style folder has no `references/` folder, create it and fill
   it with several high-quality images found online (or the user's own files). If it already
   has images, use those. Judge every image by three criteria:
   * **looks**: it is a good picture, sharp and large enough to show the line and the surface;
   * **fit**: it shows what is typical of the style, not an exception;
   * **drawability**: the image model can work in this style. Clear shapes, a readable
     technique and an ordinary subject are easier than dense crowds, tiny detail or damage.
3. **Pick the best reference** by the same three criteria. Look at the images themselves, not
   only their titles. Prefer one without text, frames or watermarks.
   With `bg_removal`, prefer one whole subject that stands clear of a plain background.
4. **Write the style paragraph** (`prompt`), and make the chosen image the `reference.png` in
   the style root. The `create_style` call at the end of step 5 writes both. See "The style
   paragraph" below.
5. **Create the style**: call `create_style` with the output settings from step 1 and the model.
   See "Settings" below. With `bg_removal` it also removes the background of the
   reference, for about $0.01.
6. **Redraw the reference**, so that `reference.png` is an image the model made itself. Call
   `draw_style_sample` with a subject that describes what the reference shows (who, doing what,
   where; no style words). When a sample is as good as the original, copy it over
   `reference.png`. The original stays in `references/`.
   With `bg_removal`, samples are cut out already, so the copy is too.
7. **Come up with several scenes**, five or six, that suit the style and differ from the
   reference and from each other: one character, a group in action, an animal, a building or
   landscape, an interior, an object. With `bg_removal`, use single
   subjects without a setting instead: characters, animals, objects, a building. Keep this list fixed, so versions can be compared. Start
   each scene's text differently: a sample's file name is its first 40 characters and the seed.
8. **Draw each scene** with `draw_style_sample`.
9. **Run the improvement loop** below, until its 100 drawings are spent.

## Choosing the output settings

First work out what the images are for: what kind of image, where it is shown and how large, what
is behind it, and whether it carries words. Look for the answer in the request, the user's files
and the project the images go into (a game, a web page, a book). Then choose every setting to suit
that use; do not leave one at its default without thinking about it.

**Ask the user when the use is not 100% clear, or when you are not sure about a setting.** A
wrong guess is expensive: it is found out after the images are paid for, and a new size or text
setting means drawing them all again. Ask everything open in one message, in
the user's terms ("Will these be printed, and how large?", not "1K or 2K?"), and say what you would
choose and why. Do not ask what the request already answers. When the use and the settings
are clear, do not ask: tell the user in a line or two what you chose and why, and go on.

Usual choices, to adapt to the case:

| Images for | Shape and tier | `bg_removal` | `no_text` | `normalization` |
|---|---|---|---|---|
| Game sprites, icons, stickers, UI assets | 1:1, 1K (a tall or wide subject: 2:3 or 3:2) | true | true | by the look |
| Storyboard, video frames | the video's shape, usually 16:9, 1K | false | true | by the look |
| Picture book, printed illustration | the page's shape, 2K or 4K by print size | false | true: the words are typeset | by the look |
| Comic | the panel's shape, 1K; 2K for print | false | ask: lettering drawn or added later? | by the look |
| Poster, cover | 2:3 or the format's shape, 2K; 4K for large print | false | ask: slogan drawn or added later? | by the look |
| Web page, blog or slide illustration | the slot's shape, 1K; 2K for full width | false; true if it must sit on the page's colour | true | by the look |
| Game or app background | the screen's shape, 2K | false | true | by the look |

**Size.** Choose the shape first, from the place the image goes to, then the smallest tier that is
large enough there. DejaDrew never enlarges or crops, and a new size makes every image stale.

* On a screen, take at least the pixels the image is shown at, and twice that for sharp
  (high-density) screens when it matters. In print, take the inches times 300, or times 150 for a
  poster seen from a distance.
* If that falls between two tiers, take the larger. If no size below fits, see "When the size
  you want is not supported".
* Do not take a larger tier just in case: it costs more for every draw, failed ones included.
* The default model has these sizes; turn them for a portrait shape (21:9 has none). For another
  model, the error of `create_style` lists its sizes.

| Shape | 1K, about $0.03 | 2K, about $0.05 | 4K, about $0.11 |
|---|---|---|---|
| 1:1 | 1024x1024 | 2048x2048 | 4096x4096 |
| 5:4 | 1152x928 | 2304x1856 | 4608x3712 |
| 4:3 | 1200x896 | 2400x1792 | 4800x3584 |
| 3:2 | 1264x848 | 2528x1696 | 5056x3392 |
| 16:9 | 1376x768 | 2752x1536 | 5504x3072 |
| 21:9 | 1584x672 | 3168x1344 | 6336x2688 |

**Normalization** depends on the look, not on the use. Turn it on for line work (pencil, ink,
pen) on plain light paper, when the images are seen side by side and uneven stroke weight or
darkness would show. Leave it off for painted, photographic, textured or flat-colour looks
without lines, and for dark paper. If you are unsure, start with it off and compare a few samples
with it on in the improvement loop; ask the user only if the two are a matter of taste.

**Background removal.** Turn it on when the subject is placed over something else: a game scene, a
page, a coloured button, a sticker's cut line. Leave it off when the picture has scenery of its own
or fills its frame. If only some images need it (sprites and backgrounds of one game), leave
it off in the style and turn it on for their board or item. It takes images of at most 16.7
megapixels, so of the 4K sizes above only the square one works; for another
shape, see "When the size you want is not supported".

**Text.** Keep it forbidden when words are added later in a layout, a game engine or a video editor,
when they will be translated, or when nobody mentioned words: image models misspell. Allow it only when
the lettering is part of the drawing (a poster slogan, comic sound effects, a shop sign) and is
short. If only some images need it, allow it for their board or item. Text and
background removal do not go together: lettering may be cleared with the background.

## When the size you want is not supported

Try these in order:

1. **Keep the model and take its next larger size of the same shape.** The user scales it down
   afterwards. This is enough unless the exact pixels or the exact shape matter.
2. **Change the model**, when the size is worth it:

   | You need | Model | Size |
   |---|---|---|
   | larger than 4K | `google/gemini-nano-banana-3` | 8K: 8192x8192, 9984x6656, 10880x6120 |
   | exactly 16:9 (the default model is slightly wider) | `google/gemini-nano-banana-3` | 1344x756, 2720x1530, 5440x3060 |
   | 4K that is not square, with `bg_removal` | `google/gemini-nano-banana-3` | 4672x3504, 4992x3328, 5440x3060 |
   | exactly 720p | `sourceful/riverflow-v2.5-pro` | 1280x720 |
   | exactly 1440p | `bytedance-seed/seedream-5-0-flash` | 2560x1440 |
   | exactly 2160p (4K UHD) | `sourceful/riverflow-v2.5-pro` | 3840x2160 |

3. **Otherwise tell the user** that the image has to be scaled or cropped after drawing. Full HD
   (1080p) is such a case: draw 2720x1530 with `google/gemini-nano-banana-3` and scale it down.
   So is any shape other than 1:1, 5:4, 4:3, 3:2, 16:9, their portrait versions and 21:9: take the
   nearest one and leave room for the crop.

When the user's model lacks the size or is not supported at all, choose from these. All draw the same shapes:

| Model | Tiers | A draw with four references | Score | Good for |
|---|---|---|---|---|
| `google/gemini-nano-banana-2.1` | 1K, 2K, 4K | $0.045 | 94 | the default |
| `google/gemini-nano-banana-3` | 1K, 2K, 4K, 8K | $0.045 | 90 | sizes the default lacks, at the same price |
| `bytedance-seed/seedream-5-0-flash` | 2K | $0.018 | 91 | large volumes, cheap 2K |
| `bytedance-seed/seedream-5-5` | 2K | $0.066 | 91 | another look at 2K |
| `sourceful/riverflow-v2.5-pro` | 1K, 2K, 4K (smaller than the others' 4K) | $0.105 | 92 | exact video sizes, new viewpoints of a place |
| `sourceful/riverflow-v2.7-pro` | 1K, 2K, 4K | $0.16 or $0.31 | 95 | the best image; slow |

Prices are for the smallest tier, as measured in December 2026; larger ones usually cost more. The score (of 100) comes from
one test scene, so a few points mean nothing. Models that failed the scene or retire soon are left out.

A different model draws a different look, and changing it later makes every image stale. So settle it
before the samples, and ask the user when the change costs clearly more or replaces a model they chose.

## The improvement loop

Before the first iteration, save the current version: copy `prompt.md`, `config.json`,
`reference.png` and the current samples to `samples/v1/`. A sample drawn again with the same
subject and seed replaces its file, so without the copy there is nothing to compare with.

At each iteration:

1. **Find the issues** in the current drawings and in the reference. Look at each image at full
   size, next to the originals in `references/`. The biggest issue is an **AI feel**: the point
   is to make the images look genuinely drawn by a human. Typical signs:
   * even, mechanical lines, with no change of pressure, speed or confidence;
   * smooth airbrushed gradients, glow, or a glossy finish the medium cannot give;
   * the same amount of detail everywhere, with nothing left out or only suggested;
   * too much symmetry, a centred pose, a generic pretty face, a blank stare;
   * texture laid over the picture like a filter instead of coming from the tool;
   * hatching, folds or ornament that follow no form and have no purpose;
   * a modern imitation of the style instead of the style itself.

   Look also for drift from the reference, differences between the samples, and subjects or
   objects copied from the reference into other scenes.
2. **Think how to change it.** Name the most important issue and its likely cause, then change
   one thing, so the result tells you what worked:
   * the **reference**: another image from `references/`, or a new one. It must be redrawn by the
     model too: put it in as `reference.png` (with `bg_removal`, through
     `create_style`, which cuts it out), repeat step 6, then go on. Always redraw from an
     original, not from an earlier redraw, because the model's habits add up;
   * the **style paragraph**: sharpen, reorder or shorten it. Describe what the hand and the tool
     do; "looks human" or "not AI" says nothing the model can draw;
   * whether **normalization** is on;
   * the **model** or its `quality`;
   * the **size**.
3. **Redraw the images** with the same subjects and seeds. To save drawings, try a change on the
   two or three scenes that show the issue most, then draw the rest only if it helped.
4. **Estimate whether the new images are better.** Compare each with the same scene in the last
   saved version: does it look more drawn by hand, is it closer to the style, did anything get
   worse? Judge the whole set, not one lucky image.
   * **Better**: save it as the next version (`samples/v2/`, `v3/`, ...) and go on from it.
   * **Not better**: roll back. Copy the last saved version's files and samples back, and come
     up with a different idea, not a variation of the one that failed.

Keep a short log in `samples/log.md`: for each iteration the issue, the change, the drawings
used so far and the verdict. It stops you from trying a failed idea twice.

**Budget: 100 drawings in the entire loop. Stop after that.** Count every `draw_style_sample`
call of the loop, redraws of the reference included; a result with `"cached": true` is free and
does not count. Do not start a change you cannot finish and compare within the budget. Tell the
user before the loop that it can take 100 paid drawings. At the end, leave the best saved
version in the style folder, check it with `get_style`, and show the user the final samples,
the spend and the issues that remain.

## The style paragraph

It names no subject: no characters, places or objects from the reference. Describe:

* the medium and surface (graphite on white paper, gouache, flat vector, pixel art);
* linework: weight, taper, sketchiness, outlines or none;
* shading and colour: palette, how colour is applied, value range, hatching or washes;
* light: direction, softness;
* detail hierarchy: where detail goes, what is simplified toward the edges;
* rendering character: proportions, how stylized, the mood;
* background and composition habits: plain paper, vignette or none, negative space.

Write it in plain declarative sentences. Say what is absent too ("no paper texture, no
border") when the model tends to add it.

## Settings

`create_style` replaces every file of the style and fills what you leave out with defaults. To
change one setting later, edit `config.json`. These are the settings of a whole project: a board, a
scene, an element or the key art can override any of them in a `config.json` of its own.

**Model**

* `model`: an OpenRouter image model. Use `google/gemini-nano-banana-2.1` by default. Take
  another only when the user asks for it, when this one lacks the size you need (see "When the
  size you want is not supported"), or when the improvement loop shows that it cannot draw the style. OpenAI models need `quality` (`low`, `medium`, `high`, `auto`); use
  `null` for others.
* `max_reference_images` (default 8: the total images one request may attach; a model that takes fewer has the last word) and `reference_order` (default style, background, character,
  sketch) are only in the file, not in `create_style`. Some models weigh the first or the last image more; change the order per
  model if results show it.

**Output**, passed to `create_style` under the same names.
How to choose them is in "Choosing the output settings" above.

* `width`, `height`: the size of every image. It must be a size the model draws by itself,
  because DejaDrew never resizes or crops: another size is an error that lists the sizes of
  that model, and costs nothing. Each model has its own, so a new model often needs a new size.
* `normalization` (default false) nudges every image toward the reference's stroke width,
  line darkness and wash tone, which keeps line art consistent across images. There is
  nothing to tune: the look is measured from `reference.png` each time an image is
  normalized, so a new reference takes effect at once.
* `no_text` (default true) makes every request forbid text in the image.
* `bg_removal` (default false) makes the background of every image transparent, key art and
  places included. A model keeps the main subject and clears the rest, for about
  $0.01 more per image. It is the first step after drawing; normalization then works on the
  subject alone. A single board or item can turn it on or off in its own `config.json`. Have
  the style paragraph ask for one subject on a plain flat background with no cast shadow, in
  a colour the subject does not have. Check the edges in the samples: each is shown on
  `weak_color` and on `strong_color`. To turn it on for an existing style, call `create_style`
  again, so that the reference is cut out too.
* `weak_color` (default `white`) is put behind a transparent image when it is sent to the image
  model as a reference, and in the first of the two panels you score it from. A colour name, a
  hex value such as `#f4f1ea`, or `checkboard` for a pattern of white and gray squares. White
  is right for almost every style, white subjects included. When the style paragraph names no
  background, the image model copies a plain `weak_color` as the background of its picture, so
  name the background there, and take another `weak_color` only for a reason you can see in the
  samples.
* `strong_color` (default `magenta`) is behind the second panel, where halos, holes and leftover
  background show. A colour name or a hex value. The subject must not have it: for a pink or
  purple one take `lime` or `blue`. The image model never sees it.

Whether a style is monochrome is not a setting: it is read from `reference.png`, and
`get_style` shows it as `monochrome`. A reference without colour gives gray images when
normalization is on, and its prompts should name no colours.

**Thresholds** (`quality_rules`), two sets. `scene_thresholds` (scenes) default
to style 80, elements 80, technical 70, scene 80. `reference_thresholds` (the reference
items: elements, which use style, description and technical, and the key art, which
uses style, elements, technical and scene) default to style 80, elements 89,
description 89, technical 70, scene 89. `scene_attempts` 5, `reference_attempts` 15.
Keep the reference bars high: every scene inherits the mistakes of an element image
and of the key art. Raise a bar the style needs most, lower technical for loose
sketchy styles that the scorer misreads, and set a criterion to `null` to skip it.

## Rights and names

* Do not name living artists in the style paragraph, and do not set out to copy a living
  artist's personal style. Describe the visual qualities instead.
* Use a reference image only when you have the right to use it: your own work, licensed
  or public-domain material, or an image the user provides and has rights to. Do not
  reuse copyrighted images as the reference without that right.
