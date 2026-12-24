# Creating a style

A style is a folder that describes a look in general, independent of any subject. Many
projects can use it: `create_project` copies it, without `references/` and `samples/`.

```
my_style/
  prompt.md            style paragraph sent with every request
  model.json           {"model", "quality", "max_reference_images", "reference_order"}
  size.json            {"width", "height"}
  normalization.json   measured constants plus "enabled", "is_monochrome", "transparent", "no_text"
  quality.json         {"scene_thresholds": {...}, "reference_thresholds": {...}, "scene_attempts", "reference_attempts"}
  reference.png        one image that shows the style
  references/          candidate images found for the style; the tools do not read it
  samples/             test images from draw_style_sample, saved versions and the log
```

`create_style` writes it all and validates it. Edit the JSON files by hand afterwards if
needed; `get_style` checks them.

`list_styles` shows the ready-made styles. `create_project` takes one by name, so check
there first.

## Steps

The goal is a style whose images look drawn by a person. Steps 1 to 7 give a first version;
the improvement loop in step 8 is where most of the quality comes from.

1. **Find references.** If the style folder has no `references/` folder, create it and fill
   it with several high-quality images found online (or the user's own files). If it already
   has images, use those. Judge every image by three criteria:
   * **looks**: it is a good picture, sharp and large enough to show the line and the surface;
   * **fit**: it shows what is typical of the style, not an exception;
   * **drawability**: the image model can work in this style. Clear shapes, a readable
     technique and an ordinary subject are easier than dense crowds, tiny detail or damage.
2. **Pick the best reference** by the same three criteria. Look at the images themselves, not
   only their titles. Prefer one without text, frames or watermarks.
3. **Write the style paragraph** (`prompt`), and make the chosen image the `reference.png` in
   the style root. The `create_style` call at the end of step 4 writes both. See "The style
   paragraph" below.
4. **Derive the settings**: normalization constants (`measure`), standard size and model. See
   "Settings" below. Then call `create_style`.
5. **Redraw the reference**, so that `reference.png` is an image the model made itself. Call
   `draw_style_sample` with a subject that describes what the reference shows (who, doing what,
   where; no style words). When a sample is as good as the original, copy it over
   `reference.png`. The original stays in `references/`.
6. **Come up with several scenes**, five or six, that suit the style and differ from the
   reference and from each other: one character, a group in action, an animal, a building or
   landscape, an interior, an object. Keep this list fixed, so versions can be compared. Start
   each scene's text differently: a sample's file name is its first 40 characters and the seed.
7. **Draw each scene** with `draw_style_sample`.
8. **Run the improvement loop** below, until its 100 drawings are spent.

## The improvement loop

Before the first iteration, save the current version: copy `prompt.md`, the JSON files,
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
     model too: put it in as `reference.png`, repeat step 5, then go on. Always redraw from an
     original, not from an earlier redraw, because the model's habits add up;
   * the **style paragraph**: sharpen, reorder or shorten it. Describe what the hand and the tool
     do; "looks human" or "not AI" says nothing the model can draw;
   * the **normalization constants**, or whether normalization is on at all;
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
change one setting later, edit its file.

**Model and size**

* `model`: an OpenRouter image model, such as `google/gemini-3-pro-image` or
  `openai/gpt-image-2`. OpenAI models need `quality` (`low`, `medium`, `high`, `auto`);
  use `null` for others.
* `width`, `height`: the default size of every image. The request asks for the nearest
  standard ratio and crops to the exact size. Boards and scenes can override it.
* `model.json` also holds `max_reference_images` (default 8: the total images one
  request may attach) and `reference_order` (default style, background, character,
  sketch). Some models weigh the first or the last image more; change the order per
  model if results show it.

**Normalization** (optional) nudges every image toward the reference's stroke width,
line darkness and wash tone, which keeps line art consistent across images.

* Run `measure` on the original reference, not on its redraw: the constants should come
  from the real drawing. It returns `ref_width`, `stroke_width`,
  `line_values`, `wash_values` and `is_monochrome`.
* Pass them as `normalization`, with `"enabled": true`. It works best for drawn styles
  on a plain light background; leave it disabled for painterly or photographic ones.
* `is_monochrome: true` also tells the prompting rules to avoid colour words.
* `transparent: true` makes the background transparent (sprites, icons, stickers, UI
  assets). The style should then draw subjects on a plain flat background.
* `no_text` (default true) makes every request forbid text in the image. Set it to
  false only for a style whose images need text (comics, signs, UI mock-ups).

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
