# Creating a style

A style is a folder that describes a look in general, independent of any subject. Many
projects can use it: `create_project` copies it.

```
my_style/
  prompt.md            style paragraph sent with every request
  model.json           {"model", "quality", "max_reference_images", "reference_order"}
  size.json            {"width", "height"}
  normalization.json   measured constants plus "enabled", "is_monochrome", "transparent", "no_text"
  quality.json         {"scene_thresholds": {...}, "reference_thresholds": {...}, "scene_attempts", "reference_attempts"}
  reference.png        one image that shows the style
  samples/             test images from draw_style_sample
```

`create_style` writes it all and validates it. Edit the JSON files by hand afterwards if
needed; `get_style` checks them.

`list_styles` shows the ready-made styles. `create_project` takes one by name, so check
there first.

## Steps

1. **Gather one image or a few** that show the style (your own files, or images found
   with web search). Pick the best one as `reference_image`. It should show the style
   clearly on an ordinary subject, without text.
2. **Write the style paragraph** (`prompt`). It names no subject: no characters, places
   or objects from the reference. Describe:
   * the medium and surface (graphite on white paper, gouache, flat vector, pixel art);
   * linework: weight, taper, sketchiness, outlines or none;
   * shading and colour: palette, how colour is applied, value range, hatching or washes;
   * light: direction, softness;
   * detail hierarchy: where detail goes, what is simplified toward the edges;
   * rendering character: proportions, how stylized, the mood;
   * background and composition habits: plain paper, vignette or none, negative space.

   Write it in plain declarative sentences. Say what is absent too ("no paper texture, no
   border") when the model tends to add it.
3. **Pick the model and size.**
   * `model`: an OpenRouter image model, such as `google/gemini-3-pro-image` or
     `openai/gpt-image-2`. OpenAI models need `quality` (`low`, `medium`, `high`, `auto`);
     use `null` for others.
   * `width`, `height`: the default size of every image. The request asks for the nearest
     standard ratio and crops to the exact size. Boards and scenes can override it.
   * `model.json` also holds `max_reference_images` (default 8: the total images one
     request may attach) and `reference_order` (default style, background, character,
     sketch). Some models weigh the first or the last image more; change the order per
     model if results show it.
4. **Normalization** (optional): nudges every image toward the reference's stroke width,
   line darkness and wash tone, which keeps line art consistent across images.
   * Run `measure` on the reference. It returns `ref_width`, `stroke_width`,
     `line_values`, `wash_values` and `is_monochrome`.
   * Pass them as `normalization`, with `"enabled": true`. It works best for drawn styles
     on a plain light background; leave it disabled for painterly or photographic ones.
   * `is_monochrome: true` also tells the prompting rules to avoid colour words.
   * `transparent: true` makes the background transparent (sprites, icons, stickers, UI
     assets). The style should then draw subjects on a plain flat background.
   * `no_text` (default true) makes every request forbid text in the image. Set it to
     false only for a style whose images need text (comics, signs, UI mock-ups).
5. **Choose thresholds** (`quality_rules`), two sets. `scene_thresholds` (scenes) default
   to style 80, elements 80, technical 70, scene 80. `reference_thresholds` (the reference
   items: elements, which use style, description and technical, and the key art, which
   uses style, elements, technical and scene) default to style 80, elements 89,
   description 89, technical 70, scene 89. `scene_attempts` 5, `reference_attempts` 15.
   Keep the reference bars high: every scene inherits the mistakes of an element image
   and of the key art. Raise a bar the style needs most, lower technical for loose
   sketchy styles that the scorer misreads, and set a criterion to `null` to skip it.
6. **Test** with `draw_style_sample` on two or three different subjects (a character, a
   place, an object). Look at each sample against the reference. If they drift, sharpen
   the paragraph where they drift and draw again (another seed, or the same seed after
   the change). Samples go to `<style>/samples/` and are not copied into projects.

## Rights and names

* Do not name living artists in the style paragraph, and do not set out to copy a living
  artist's personal style. Describe the visual qualities instead.
* Use a reference image only when you have the right to use it: your own work, licensed
  or public-domain material, or an image the user provides and has rights to. Do not
  reuse copyrighted images as the reference without that right.
