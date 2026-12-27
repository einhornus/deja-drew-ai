# DejaDrew: reference

Lookup material: folder layout, cache and rollback, status, common tasks. The way of working is in
the `project` guide.

## Folder layout

```
my_project/
  style/                    the project's copy of the style
  elements/<name>/          meta.json {"type": ...}, prompt.md, sketch.png?, config.json?, image.png
  key_art/                  prompt.md, elements.json, sketch.png?, config.json?, image.png
  boards/<board>/           config.json?
    <scene>/                prompt.md, elements.json, sketch.png?, config.json?, image.png
  .dejadrew/cache.sqlite    image cache, draw log, scores, spend
```

## Settings

`style/config.json` holds them all (what they do: the `style-creation` guide). A `config.json?`
above holds only the settings that differ there, for example `{"bg_removal": false}` or
`{"scene_thresholds": {"technical": 60}}`. Any setting can be overridden. Each comes from the
deepest file that has it: the item, then its board (for a scene), then the style. Thresholds
are taken criterion by criterion, so that example changes `technical` only.

`add_board` and `add_scene` write the settings you pass and keep the others; to drop an
override, delete its line from the file. They take every setting but `max_reference_images` and
`reference_order`: write those by hand. A board or an item with another `model` often needs
another size too, and an OpenAI model needs a `quality`. `get_style` shows the style's own
values, and `preview_request` the model and size an item gets.

Files named `model.json`, `output.json` or `quality.json` are from an older version. They still
work, but `config.json` wins: put a change there.

A change of `model`, `quality`, `reference_order`, size or `no_text` changes the request, so the images it reaches become `stale`.
`normalization` and `bg_removal` run after the model, so a change of those makes nothing
stale: apply it to an image already drawn with `restore_image`, for free (removing a
background for the first time costs about $0.01). Doing that to an element
or the key art changes its image, so the scenes drawn from it do become `stale`.

`weak_color` is what transparent references are sent on, so a change of it makes the images
drawn from transparent references `stale`, and no others. `strong_color` is only for scoring: a
change of it makes nothing stale. Nor does a change of a threshold or an attempt limit: it counts
from the next `check_quality`, and verdicts already given stay.

## Cache, rollback, history

* The cache key covers the model, quality, the full request text, the attached images,
  the size and the seed. The same inputs and seed return the stored image and bill
  nothing.
* `image.png` is always the most recent draw or edit of its target.
* **Rollback**: `get_history` lists every draw and edit with its `draw` number, prompt,
  scores and cost. `restore_image` with that number brings the image back for free. If the
  prompt has changed since, set the old one again too, or the item shows as `stale`.
* Drawing an earlier seed again with the same inputs is free as well, but that does not
  bring back an edit: its result depends on the image it edited.

## Status

`get_status` lists every item with one state:

* `missing`: no image yet.
* `blocked`: no image, and the last attempt was refused.
* `stale`: its inputs changed since it was drawn: its prompt, sketch, model or size, an element
  image it uses, the key art (for a scene), or the style. Redraw it.
* `unscored`: drawn but not checked with `check_quality`.
* `rejected`: checked and not accepted (for example the best of a round that hit the
  limit).
* `ok`.

It also returns the spend: total cost, draws, billed draws (cache misses), background
removals, and billed calls whose cost OpenRouter did not report.

## Common tasks

* **Change a design**: edit the element's prompt (`add_element` again) or its sketch,
  redraw it, then redraw what `get_status` marks `stale`: the key art first if it shows
  that element, then the scenes.
* **Add a character**: `add_element`, draw it, update the `elements` of the scenes it
  appears in (`add_scene` again), draw those.
* **Another size** (for example 9:16 for vertical video): a new board with that size, or
  the size on single scenes; same prompts and elements. It must be a size the model can draw.
* **"cannot draw WxH"**: nothing is resized, so the model must draw that size itself. Tell the
  user, and agree on one of the sizes the error lists before you change `config.json`: the
  images already drawn at the old size become `stale`.
* **Too many reference images**: a request may attach `max_reference_images`, and never more than
  the model takes; an edit attaches the current image too. The error says how many to drop. Always
  go in this order, and stop as soon as the request fits (`preview_request` checks it for free):
  1. If the error says `config.json` is the limit and the model takes enough, raise
     `max_reference_images` in the style's `config.json`. Nothing becomes stale.
  2. If it is an edit, redraw with a reworded prompt instead: that attaches one image less.
  3. Drop from `elements` those the prompt does not name.
  4. Remove the sketch (`set_sketch` with an empty path) and put its layout in the prompt.
  5. Drop the elements that are smallest or furthest away in the picture, and describe each in
     the prompt in a few words from its own prompt.
  6. If a main character would have to go, stop and ask the user: split the scene in two, or use a
     model that takes more images (that makes the drawn images stale).
* **Restyle**: `create_project` with another style, then add the same elements and
  scenes and draw them.
* **Artist sketches**: `set_sketch` on each item, then draw.
* **Imported artwork**: `normalize` an image drawn elsewhere, so it gets the same
  background removal and normalization as the images drawn here.
* **Sprites, icons, stickers**: `"bg_removal": true` and a size the model can draw
  in `config.json`: the style's for a project of assets, a board's for a few. The images are saved with a
  transparent background; as references for other draws they are sent on
  `weak_color`. Draws show them to you on `weak_color` and on `strong_color`, and `view_image` does
  the same for any image file. A viewer that puts black behind a transparent file makes dark lines
  vanish: that is the viewer, not the image.
