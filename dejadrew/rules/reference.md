# DejaDrew: reference

Lookup material: folder layout, cache and rollback, status, common tasks. The way of working is in
the `project` guide.

## Folder layout

```
my_project/
  style/                    the project's copy of the style
  elements/<name>/          meta.json {"type": ...}, prompt.md, sketch.png?, image.png
  key_art/                  prompt.md, elements.json, sketch.png?, image.png
  boards/<board>/           size.json? (overrides the style size for its scenes)
    <scene>/                prompt.md, elements.json, sketch.png?, size.json?, image.png
  .dejadrew/cache.sqlite    image cache, draw log, scores, spend
```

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

It also returns the spend: total cost, draws, billed draws (cache misses), and billed
draws whose cost OpenRouter did not report.

## Common tasks

* **Change a design**: edit the element's prompt (`add_element` again) or its sketch,
  redraw it, then redraw what `get_status` marks `stale`: the key art first if it shows
  that element, then the scenes.
* **Add a character**: `add_element`, draw it, update the `elements` of the scenes it
  appears in (`add_scene` again), draw those.
* **Another size** (for example 9:16 for vertical video): a new board with that size, or a
  `size.json` on the scenes; same prompts and elements.
* **Restyle**: `create_project` with another style, then add the same elements and
  scenes and draw them.
* **Artist sketches**: `set_sketch` on each item, then draw.
* **Imported artwork**: `normalize` an image drawn elsewhere so it matches the project's
  look.
* **Sprites, icons, stickers**: a style with `"transparent": true` in
  `normalization.json` and the asset size in `size.json`.
