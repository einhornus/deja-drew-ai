# DejaDrew: how a project works

DejaDrew draws image assets of any kind (storyboards, key art, character sheets,
backgrounds, posters, sprites). Every image of a project shares the same characters and
backgrounds and is drawn in the same style.

You (the agent) write and edit every prompt, decide what to draw and when, look at each
image, score it with the `quality` guide, and choose between a redraw, an edit
and a rollback. The server keeps the files, builds each image request the same way every
time, calls the image model, normalizes, caches, applies the quality gate, and tracks
status, history and spend. It makes no other AI call.

Read this guide first. The others are for one step each: call `get_guide` with the name.

| Guide | Read it |
|---|---|
| `prompting` | before you write the first prompt |
| `quality` | before you score the first image |
| `style-creation` | only to make a new style |
| `reference` | for the folder layout, status meanings, rollback and common tasks |

## Key rules

A summary of what goes wrong most often. The guides hold the full rules.

1. A scene prompt says who is there, what they are doing and where. It never says how an element
   looks and never names a style: both are attached as images.
2. Name each element exactly as its reference title does, and list exactly the visible ones.
3. Keep the picture simple. Ask for no text in it, unless the style allows text.
4. Work in order: elements until accepted, then key art, then scenes.
5. Look at the image *and* at the files it is compared with before you score. Reasoning first,
   then deviations, then the score.
6. Stop at the first criterion under its threshold. Edit for a local flaw, redraw for a broad one.
7. If a draw times out, call it again with the same seed: it waits for the first call and does not
   pay twice.
8. If a guide is no longer in view (a long session, a summarized conversation, a subagent that
   writes or scores), call `get_guide` again before going on.
9. Every draw costs money. Before a large batch, agree on it with the user.

## Abstractions

* **Style**: a folder (`prompt.md`, `config.json`, `reference.png`) that describes a look in
  general. Reusable. See the `style-creation` guide.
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
  optional settings of its own.
* **Board**: a named folder that groups scenes. It holds no order and no story: you keep
  that context.

Key art, elements and scenes can each have a `sketch.png` (set with `set_sketch`), used
as a composition guide. Prompts are plain markdown files; a human may edit them or add a
sketch at any time.

## Targets

Names are slugs (`[a-z0-9_-]+`). A **target** is an item's path relative to the project:
`key_art`, `elements/fox`, `boards/board1/scene1`.

**Settings** are all in `style/config.json`: the model (`model`, `quality`,
`max_reference_images`, `reference_order`), the output (`width`, `height`, `normalization`,
`no_text`, `bg_removal`, `weak_color`, `strong_color`) and the quality gate
(`scene_thresholds`, `reference_thresholds`, `scene_attempts`, `reference_attempts`). A
board, a scene, an element or the key art can override any of them in its own
`config.json`, which holds only the settings it changes. Each setting comes from the
deepest file that has it: the item, then its board, then the style. `add_board` and
`add_scene` write theirs; for an element or the key art, write the file by hand.

## Order of work

1. Style: pick or create one (`list_styles`, `get_style`, `create_style`, `draw_style_sample`).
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
2. Score those criteria with the `quality` guide (reasoning, then deviations,
   then the score), in the order given (style, elements, technical, scene), and stop at
   the first one under its threshold.
3. Call `check_quality` with the target, the seed and the scores.
   * `accept`: done.
   * Not accepted: draw again with the next seed (seed + 1). You may also reword the
     prompt, or switch to an edit for a local fix. Give an edit a new seed too.
   * `stop`: the attempt limit is reached (`scene_attempts` for scenes,
     `reference_attempts` for elements and key art). Call
     `restore_image` with the `best_draw` it names: that brings the best image back for
     free, drawn or edited. If `check_quality` notes that `best_draw` was drawn from other
     inputs, also set the prompt `get_history` shows for it.

`config.json` holds two threshold sets: `scene_thresholds` (scenes) and
`reference_thresholds` (elements and key art, the images every scene is drawn from, so
held to a higher bar). A criterion with a `null` threshold is not scored. With every threshold of an item's set null, there is no loop: it is `ok` once drawn.
A draw returns the thresholds that apply to its item, overrides included.

## Refusals

When the image model refuses, the draw returns `{"status": "blocked", "message": ...}`.
Reword `prompt.md` (the `prompting` guide, "Refusals") and draw again. Auth,
credit and server problems are tool errors: rewording does not help.

You never have to make a request smaller: when the model refuses large reference images, the server
sends compact copies by itself. Never shrink, crop, recompress or replace an `image.png` or
`reference.png` to get a draw through. If a draw says there are too many reference images, follow
"Too many reference images" in the `reference` guide.
