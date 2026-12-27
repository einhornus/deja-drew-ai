# DejaDrew: reference

Lookup material: folder layout, cache and rollback, status, common tasks. The way of working is in
the `project` guide.

## Folder layout

```
my_project/
  style/                    the project's copy of the style
  elements/<name>/          meta.json {"type": ...}, prompt.md, sketch.png?, output.json?, image.png
  key_art/                  prompt.md, elements.json, sketch.png?, output.json?, image.png
  boards/<board>/           output.json?
    <scene>/                prompt.md, elements.json, sketch.png?, output.json?, image.png
  .dejadrew/cache.sqlite    image cache, draw log, scores, spend
```

## Output settings

`style/output.json` holds them all: `width`, `height`, `normalization`, `no_text`,
`bg_removal`, `weak_color`, `strong_color` (what they do: the `style-creation` guide). An `output.json?` above holds only
the settings that differ there, for example `{"bg_removal": false}`. Each setting comes from
the deepest file that has it: the item, then its board (for a scene), then the style.

`add_board` and `add_scene` write the settings you pass and keep the others; to drop an
override, delete its line from the file. `get_style` shows the style's own values, and
`preview_request` the size an item gets.

A change of size or `no_text` changes the request, so the images it reaches become `stale`.
`normalization` and `bg_removal` run after the model, so a change of those makes nothing
stale: apply it to an image already drawn with `restore_image`, for free (removing a
background for the first time costs about $0.01). Doing that to an element
or the key art changes its image, so the scenes drawn from it do become `stale`.

`weak_color` is what transparent references are sent on, so a change of it makes the images
drawn from transparent references `stale`, and no others. `strong_color` is only for scoring: a
change of it makes nothing stale.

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
* `stale`: its inputs changed since it was drawn: its prompt, sketch or size, an element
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
  user, and agree on one of the sizes the error lists before you change `output.json`: the
  images already drawn at the old size become `stale`.
* **Restyle**: `create_project` with another style, then add the same elements and
  scenes and draw them.
* **Artist sketches**: `set_sketch` on each item, then draw.
* **Imported artwork**: `normalize` an image drawn elsewhere, so it gets the same
  background removal and normalization as the images drawn here.
* **Sprites, icons, stickers**: `"bg_removal": true` and a size the model can draw
  in `output.json`: the style's for a project of assets, a board's for a few. The images are saved with a
  transparent background; as references for other draws they are sent on
  `weak_color`. Draws show them to you on `weak_color` and on `strong_color`, and `view_image` does
  the same for any image file. A viewer that puts black behind a transparent file makes dark lines
  vanish: that is the viewer, not the image.
