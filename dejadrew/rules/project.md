# DejaDrew: how a project works

DejaDrew draws image assets of any kind (storyboards, key art, character sheets,
backgrounds, posters, sprites). Every image of a project shares the same characters and
backgrounds and is drawn in the same style.

You (the agent) write and edit every prompt, decide what to draw and when, look at each
image, score it with `dejadrew://guide/quality`, and choose between a redraw, an edit
and a rollback. The server keeps the files, builds each image request the same way every
time, calls the image model, normalizes, caches, applies the quality gate, and tracks
status, history and spend. It makes no other AI call.

## Abstractions

* **Style**: a folder (`prompt.md`, `model.json`, `size.json`, `normalization.json`,
  `quality.json`, `reference.png`) that describes a look in general. Reusable. See
  `dejadrew://guide/style-creation`.
* **Project**: a folder. `create_project` copies the style into `<project>/style`; that
  copy is what the project uses from then on. Every tool takes the project path first;
  the server keeps no session state.
* **Key art** (optional): one picture that fixes how this project looks in its style,
  like the key art of a film. It shows the main elements together in one scene: it lists
  its elements like a scene does, so it is drawn after them, with their images attached.
  Once drawn, it is attached to every scene request as the style reference, and the
  "style" criterion of every scene is scored against it. Every scene depends on it, so it
  passes the stricter reference thresholds, as elements do. Elements never use it: they
  are drawn from `style/reference.png`. Without key art, `style/reference.png` is the
  style reference of the scenes too.
* **Element**: anything that recurs and must look the same each time. `character` (a
  person, creature or object) or `background` (an environment). No prop type and no
  variants: a prop is a `character` element or is described in a scene prompt or sketch;
  a variant (winter outfit, older version) is a separate element (`fox`, `fox_winter`).
* **Scene**: one final image: a prompt, the elements visible in it, an optional sketch,
  an optional size.
* **Board**: a named folder that groups scenes. It holds no order and no story: you keep
  that context.

Key art, elements and scenes can each have a `sketch.png` (set with `set_sketch`), used
as a composition guide. Prompts are plain markdown files; a human may edit them or add a
sketch at any time.

## Hierarchy and targets

```
my_project/
  style/                    the project's copy of the style
  elements/<name>/          meta.json {"type": ...}, prompt.md, sketch.png?, image.png
  key_art/                  prompt.md, elements.json, sketch.png?, image.png
  boards/<board>/           size.json? (overrides the style size for its scenes)
    <scene>/                prompt.md, elements.json, sketch.png?, size.json?, image.png
  .dejadrew/cache.sqlite    image cache, draw log, scores, spend
```

Names are slugs (`[a-z0-9_-]+`). A **target** is an item's path relative to the project:
`key_art`, `elements/fox`, `boards/board1/scene1`. Size: scene `size.json`, then board,
then style; elements and key art always use the style size.

## Order of work

1. Style: pick or create one (`get_style`, `create_style`, `draw_style_sample`).
2. `create_project`.
3. Elements: `add_element`, then `draw_element` each one until accepted.
4. Key art, if wanted: `set_key_art` with the elements it shows, then `draw_key_art`
   until accepted. It cannot be drawn before the images of its elements exist.
5. Scenes: `add_board`, `add_scene`, then `draw_scene`. A scene cannot be drawn before the
   images of its elements exist, nor while the key art has a prompt but no image.

`preview_request` shows the exact request (text and images) without spending credit.

## The quality loop (every image)

1. Draw (or edit) with a seed. The tool returns the image and the criteria to score, each
   with its threshold and the files to compare against.
2. Score those criteria with `dejadrew://guide/quality` (reasoning, then deviations,
   then the score), in the order given (style, elements, technical, scene), and stop at
   the first one under its threshold.
3. Call `check_quality` with the target, the seed and the scores.
   * `accept`: done.
   * Not accepted: draw again with the next seed (seed + 1). You may also reword the
     prompt, or switch to an edit for a local fix.
   * `stop`: the attempt limit is reached (`scene_attempts` for scenes,
     `reference_attempts` for elements and key art). Draw `best_seed` again: with unchanged inputs
     that is a cache hit and restores the best image for free. If `check_quality` notes
     that `best_seed` was drawn from other inputs, first restore the prompt
     `get_history` shows for it.

`style/quality.json` holds two threshold sets: `scene_thresholds` (scenes) and
`reference_thresholds` (elements and key art, the images every scene is drawn from, so
held to a higher bar). A criterion with a `null` threshold is not scored. With every threshold of an item's set null, there is no loop: it is `ok` once drawn.

## Refusals

When the image model refuses, the draw returns `{"status": "blocked", "message": ...}`.
Reword `prompt.md` (`dejadrew://guide/prompting`, "Refusals") and draw again. Auth,
credit and server problems are tool errors: rewording does not help.

## Cache, rollback, history

* The cache key covers the model, quality, the full request text, the attached images,
  the size and the seed. The same inputs and seed return the stored image and bill
  nothing.
* `image.png` is always the most recent draw or edit of its target.
* **Rollback**: draw again with an earlier seed and the same prompt. `get_history` lists
  every seed drawn, with its prompt, scores and cost.
* An edit's result depends on the image it edited, so it is not restored by seed alone.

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
