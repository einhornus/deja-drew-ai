# DejaDrew MCP: spec

## 1. Goal

Turn the project into an MCP server that an agent (Claude Code or similar) uses to make
image assets of any kind (storyboards, key art, character sheets, backgrounds, posters,
sprites). Every image shares the same characters and backgrounds and is drawn in the same
style.

Responsibilities split like this:

| Who | Does |
|---|---|
| **Agent** | Writes and edits every prompt. Decides what to draw and when. Runs quality control by looking at each image and scoring it with the templates this server provides. Decides between redraw, edit and rollback. |
| **Server** | Keeps the project files. Builds the image request deterministically. Makes the image-generation call (the only AI call it makes). Normalizes images. Caches images. Applies the quality gate deterministically. Tracks status, history and spend. |

The server makes no LLM calls. Every rule and template the agent needs is an MCP
resource it reads.

The tools are general building blocks, not one endpoint per use case. The agent combines
them, with its own tools (web search, file access, image viewing), for any image-asset
task. The use cases below are examples of what it must support, not the full scope:

* Design a storyboard, write its prompts, then draw it.
* Search for images in a particular style, and design a Style out of them.
* Fix an issue with a certain scene: by an edit, a redraw with a reworded prompt, or a
  sketch.
* Try a style on a few test subjects before starting a project with it.
* Illustrate a picture book, comic or article: one board per chapter or page.
* Make key art or a poster for a project, then draw scenes that match its look.
* Build a character sheet: one character in several poses, angles or expressions, each a
  scene with that character element.
* Make a set of backgrounds for a game or an animation.
* Make game or UI assets (sprites, icons, stickers) with a transparent background at a
  fixed size.
* Turn an artist's rough sketches into finished images in the project style.
* Change a character's design (prompt or sketch), then find every image that depends on
  it (`stale` in `get_status`) and redraw those.
* Add a character to an existing project and draw the scenes it now appears in.
* Draw a board again at another size (for example 16:9 to 9:16 for vertical video).
* Restyle a project: create a new project with another style and the same elements and
  scenes.
* Roll an image back to an earlier version.
* Normalize artwork drawn elsewhere so it matches the project's look.
* Report a project's progress and spend: what is drawn, what is missing, stale or
  rejected, and what it cost.

## 2. Abstractions

1. **Project.** A directory. Every result lives in it, including a copy of the style.
   Tools take the project path as their first argument; the server keeps no session state.
2. **Style.** A directory of meta files plus a reference image (section 3.1). It
   describes a style in general and can be reused by many projects. `create_project`
   copies it into `<project>/style`, and the copy is what the project uses from then on.
3. **Key art.** The project's own style reference image. It is one picture that fixes how
   this project looks in its style (palette, line weight, lighting, level of detail), the
   way key art sets the look of a film or game. It shows the project's main elements
   together in one scene. It is optional. When the project has one:
   * it lists the elements it shows in its `elements.json`, like a scene, and their
     images are attached to its request, so it is drawn after them and before any scene;
   * its image is attached to every scene request as the style reference;
   * quality control scores the "style" criterion of every scene against it;
   * every scene depends on it, so it passes the stricter reference thresholds, as the
     elements do.

   `style/reference.png` comes with the style and shows the style in general. The key art
   is drawn for this project and belongs to it. Elements and the key art itself are always
   drawn and scored against `style/reference.png`; without key art, so are the scenes.
4. **Element.** Anything that recurs across scenes and must look the same every time it
   appears. Each element has a type:
   * `character`: a person, creature or object that appears in scenes;
   * `background`: an environment where a scene takes place.

   There is no separate prop type and no variants. A prop is a `character` element, or is
   described in a scene prompt or sketch. A variant (a winter outfit, an older version)
   is a separate element (`fox`, `fox_winter`), or is handled by a scene prompt or sketch.
5. **Scene.** One final image: a prompt, the list of elements in it, an optional sketch
   and an optional size override.
6. **Board.** A named folder that groups scenes. It holds no order and no story file: the
   agent keeps that context and applies the board prompting techniques (section 8).

Key art, elements and scenes can each have a `sketch.png`, usually made by a human
artist. When it exists, it goes into the image request as a composition guide.
Everything is editable for human-in-the-loop work: the prompts are plain markdown, and a
sketch can be added or replaced at any time.

## 3. Project hierarchy and file formats

```
my_project/
  style/
    prompt.md              style paragraph sent with every request
    model.json
    size.json
    normalization.json
    quality.json
    reference.png          the style in general
  key_art/                 optional; drawn after its elements, before any scene
    prompt.md              what the picture shows
    elements.json          the elements it shows, at least one
    sketch.png             optional
    image.png
  elements/
    fox/
      meta.json            {"type": "character"}
      prompt.md            appearance
      sketch.png           optional
      image.png            reference image
    forest/
      meta.json            {"type": "background"}
      prompt.md
      image.png
  boards/
    board1/
      size.json            optional; overrides style/size.json for this board
      scene1/
        prompt.md          scene content
        elements.json      ["fox", "forest"]
        sketch.png         optional
        size.json          optional; overrides the board and style size
        image.png
  .dejadrew/
    cache.sqlite           image cache, draw log, scores, spend
```

Names of elements, boards and scenes are slugs (`[a-z0-9_-]+`). A **target** is the
path of a drawable item relative to the project: `key_art`, `elements/fox` or
`boards/board1/scene1`. Tools that act on a single item take a target.

### 3.1 Style files

`prompt.md` holds the style paragraph. It names no subject.

`model.json`:
```json
{
  "model": "google/gemini-3-pro-image",
  "quality": null,
  "max_reference_images": 8,
  "reference_order": ["style", "background", "character", "sketch"]
}
```
* `quality` is required for OpenAI image models (`low|medium|high|auto`) and sent only
  to them.
* `max_reference_images` is the total cap on attached images. A request over the cap is
  refused with an error that names what to drop. Images are never silently dropped.
* `reference_order` is the order of image groups in the request. Models handle reference
  images differently, so the order is set per model. For an edit, the image being edited
  is always attached first, before these groups.

`size.json`: `{"width": 1280, "height": 720}`. The request asks for the nearest aspect
ratio OpenRouter accepts, and the PNG is cropped to the exact size. A
`size.json` in a board or scene folder overrides it. The deepest file wins: scene, then
board, then style. Elements and key art always use the style size.

`normalization.json`:
```json
{
  "enabled": true,
  "is_monochrome": true,
  "transparent": false,
  "no_text": true,
  "bg": 1.0,
  "stroke_width": 2.1,
  "line_values": [0.2, 0.35, 0.5],
  "wash_values": [0.7, 0.8, 0.9],
  "ref_width": 1280
}
```
* The keys are those of `normalize.DrawingStyle`, and `measure` fills them in.
* `is_monochrome` also tells the prompting rules to avoid colour words.
* `transparent: true` makes the background colour transparent (alpha) after
  normalization, for sprites, stickers and UI assets.
* `no_text` (default true) adds the no-text rule (`request.RULES`) to every request. Set
  it to false for a style whose images may carry text (comics, signs, UI mock-ups).

`quality.json`:
```json
{
  "scene_thresholds": {"style": 80, "elements": 80, "technical": 70, "scene": 80},
  "reference_thresholds": {"style": 80, "elements": 89, "description": 89, "technical": 70, "scene": 89},
  "scene_attempts": 5,
  "reference_attempts": 15
}
```
* `scene_thresholds` apply to scenes. `reference_thresholds` apply to the reference items,
  the images every scene is drawn from: element images (style, description, technical)
  and the key art (style, elements, technical, scene). Both sets are required.
* `scene_attempts` is the attempt limit for scenes, `reference_attempts` for elements and
  key art.
* `null` on a threshold skips that criterion.
* The default reference bars are higher than the scene ones, because every scene
  inherits the mistakes of an element image and of the key art.

## 4. Request assembly (server, deterministic)

The agent writes only the content: what the picture shows (`prompt.md`), and for an edit
the fix instruction. The server builds the full request in a fixed way, so the same
inputs always give the same request. That also keeps the cache key stable.

**Images**, in the `reference_order` from `model.json`, capped at
`max_reference_images`:
* `style`: for a scene, `key_art/image.png` if it exists, otherwise `style/reference.png`.
  Elements and the key art itself always use `style/reference.png`.
* `background` and `character`: the `image.png` of each element listed in the
  `elements.json` of the scene or the key art. An element with no image yet is an error
  that says to draw it first.
* `sketch`: the item's own `sketch.png`.

**Text and images are interleaved**, so each image comes right after the text that says
what it is for. In this order, with the content last:
1. One reference block per attached image, numbered in the order attached: a heading
   "# Reference image N of M: <title>", a note, then the image itself. A `---` line opens
   each block that follows an image, so every image stays with its own description:
   * the style image ("style reference"): match its medium, line, palette and rendering;
     only its drawing style carries over, while who and what appear, and where, come from
     the other references and the description;
   * each character, titled "Fox (character)": this character appears in the new drawing,
     recognizable at a glance, with the same look; pose, expression and action follow the
     description;
   * each background, titled "Forest (place)": the place where the scene is set,
     recognizable by its landmarks, seen from the scene's own viewpoint and framing;
   * the sketch ("composition sketch"): "follow its layout, poses and framing, not its
     rendering".
2. "# Rules": no text, letters, logos or watermarks (`request.RULES`, left out when
   `no_text` is false), then the type rules:
   * character element: one clear full figure, neutral pose, plain background;
   * background element: an empty environment with no characters;
   * scene and key art: one new drawing whose characters are every one in the character
     references plus any the scene names, each recognizably the one in its image.
3. "# Artistic style" followed by `style/prompt.md`.
4. The content: `prompt.md`, plus the edit instruction for an edit.

Tool `preview_request(project, target)` returns this request as text, each image shown where
it is attached, and the list of images without drawing, so the agent can check them before spending credit.

## 5. Drawing, cache, rollback, normalization

* Every draw and edit takes a `seed`. The cache key is the hash of: the model, quality,
  the assembled text blocks and the hashes of the attached images, in the order sent
  (including the current image for an edit), the requested size and the seed. If the key is already in
  the cache, the stored image is returned and nothing is billed.
* `<project>/.dejadrew/cache.sqlite` has these tables:
  * `images`: key → raw model bytes;
  * `draws`: target, seed, key, input hash, the content prompt (and edit instruction),
    time, cost, status (ok or blocked);
  * `scores`: target, seed, scores, accepted.
* **Rollback**: `restore_image` makes any earlier draw or edit `image.png` again from the
  stored bytes, for free. `get_history` lists them with their `draw` numbers. When the
  prompt has changed since, the restored image shows as stale until that prompt is set again.
* A repeated call for the same key while the first is still running waits for it instead of
  paying again.
* The cache stores the raw image. The server then crops it to size, normalizes it (when
  `normalization.json` is enabled) and writes `image.png`. A PNG text chunk records the
  input hash, the seed and `normalized=1`, so an image is never normalized twice.
  `image.png` is always the most recent draw of that target.
* **Refusals.** When the image model refuses the request, the tool returns
  `{"status": "blocked", "message": ...}` instead of an error. The agent rewords
  `prompt.md` (by suggestion and mood, see the prompting rules) and draws again.
  Errors for auth, credit or server problems are raised as tool errors.
* **Spend.** The cost of each draw comes from OpenRouter usage accounting when it is
  available, and is logged in `draws`.

## 6. MCP tools

`project` is a path. Every `add_*` and `set_*` tool also updates an existing item. Unless
stated otherwise, tools return `{"status": "ok", ...}`. `set_key_art`, `add_element` and
`add_scene` also return `warnings` about the prompt, which never block. Every tool carries a
title and hints: read-only, may replace files, or may cost money.

**Guides**
| Tool | Effect |
|---|---|
| `get_guide(name)` | Returns one guide (section 8). |

**Style**
| Tool | Effect |
|---|---|
| `list_styles()` | The ready-made styles, usable by name in `get_style` and `create_project`. |
| `get_style(style_path)` | Returns the parsed, validated style. |
| `create_style(path, prompt, width, height, model, quality, reference_image, normalization?, quality_rules?)` | Writes and validates a style folder. Missing normalization or quality settings get defaults. |
| `measure(image_path)` | Returns normalization constants and a monochrome guess measured from an image (`normalize.measure`). |
| `draw_style_sample(style_path, subject, seed)` | Draws a test subject in the style into `<style>/samples/`, to try a style before using it. Returns the image inline. |

**Project and items**
| Tool | Effect |
|---|---|
| `create_project(path, style_path)` | Copies the style into `path/style` and creates the folders. Returns the project summary. |
| `set_key_art(project, prompt, elements)` | Writes `key_art/prompt.md` and `elements.json`. At least one element; unknown element names are an error. Draws nothing. |
| `add_element(project, name, type, prompt)` | Writes `meta.json` and `prompt.md`. `type` is `character` or `background`. Draws nothing. |
| `add_board(project, name, width?, height?)` | Creates the board folder. When a size is given, also writes its `size.json`. |
| `add_scene(project, board, scene, prompt, elements, width?, height?)` | Writes `prompt.md` and `elements.json`. When a size is given, also writes its `size.json`. Unknown element names are an error. Draws nothing. |
| `set_sketch(project, target, image_path)` | Copies the image to `<target>/sketch.png`. An empty path removes the sketch. |
| `preview_request(project, target)` | Returns the assembled request (section 4). Draws nothing. |

**Drawing.** Each draw or edit normalizes its output automatically and returns:
* the image, inline (MCP image content), so the agent can see it;
* its path, the seed and the attempt number for this target;
* the criteria to score, each with its threshold, what to judge and the files to compare against.

| Tool | Effect |
|---|---|
| `draw_key_art(project, seed)` | Draws `key_art/image.png`, with its elements' images attached. |
| `draw_element(project, name, seed)` | Draws the element's `image.png`, with type rules. |
| `draw_scene(project, board, scene, seed)` | Draws the scene's `image.png`. |
| `edit_key_art(project, instruction, seed)` / `edit_element(project, name, instruction, seed)` / `edit_scene(project, board, scene, instruction, seed)` | Image-to-image: the current `image.png` plus the fix instruction, with the same references. The agent decides between an edit and a redraw. |
| `restore_image(project, target, draw)` | Brings an earlier draw or edit back as `image.png`, without a model call. |
| `normalize(project, image_path)` | Normalizes an image the server did not draw (imported), using the project style. |

Guard: when the project has `key_art/prompt.md` but no `key_art/image.png`, the scene
draw and edit tools refuse and tell the agent to run `draw_key_art` first.

**Quality and status**
| Tool | Effect |
|---|---|
| `check_quality(project, target, seed, scores)` | Deterministic gate. `scores` is `{criterion: {reasoning, deviations, score}}`, written in that order, as produced by the QC templates; the score must lie in the band its deviations set. Stores the scores and compares them with `quality.json`. Returns `accept`, the list of `failed` criteria, the attempts used, what to try next, and `stop: true` with `best_draw` (the highest geometric mean) once the attempt limit is reached. |
| `get_status(project)` | Every item with its state: `missing`, `stale` (its input hash changed, for example after its prompt, sketch, key art or an element image changed), `unscored`, `rejected`, `blocked` or `ok`. Also returns the project spend. |
| `get_history(project, target)` | The draws and edits of the target, each with its draw number, seed, time, input hash, the prompt it was drawn from, scores, cost, and whether it was accepted. |

## 7. Quality control flow

For each image:

1. Draw (or edit) with a seed. The tool returns the image.
2. The agent scores the criteria that have a threshold, using the `quality` guide.
   * **Scene** criteria:
     * `style`: against the key art, or `style/reference.png`;
     * `elements`: against the images of the elements in `elements.json`;
     * `scene`: against `prompt.md`;
     * `technical`.
   * **Element** criteria:
     * `style`;
     * `description`: the element image against its own `prompt.md`;
     * `technical`.
   * **Key art** criteria:
     * `style`: against `style/reference.png`;
     * `elements`: against the images of the elements in its `elements.json`;
     * `scene`: against `prompt.md`;
     * `technical`.

   Score cheap criteria first and stop at the first miss, in the order style, elements,
   technical, scene.
3. `check_quality`.
   * If it returns `accept`, the image is done.
   * Otherwise, draw again with the next seed. The agent may also reword the prompt or
     switch to an edit.
   * When it returns `stop`, call `restore_image` with `best_draw`, drawn or edited. If it
     was drawn from another prompt, `check_quality` says so, and the agent also sets the
     prompt `get_history` shows for it.
4. Scenes use `scene_thresholds` and `scene_attempts`; elements and key art use
   `reference_thresholds` and `reference_attempts`.

## 8. Guides

The guides are markdown files shipped in the package, read with `get_guide(name)` and also
served as the resources `dejadrew://guide/<name>`. Each tool's description names the guide
it relies on.

* `project`: read first. The framework, the key rules, targets, the order of work
  (style → elements → key art → scenes) and the quality loop.
* `reference`: folder layout, cache and rollback, status meanings, common tasks.
* `quality`: the QC templates, one per criterion. They also give the output shape expected by `check_quality`, the
  rule "reason first, then score", the shared scale (score bands set by the deviations
  found) and a severity table per criterion.
* `style-creation`: how to build a style:
  * find references into `references/` and pick the best by looks, fit to the style and how
    easily the model can draw it;
  * write a style paragraph that names no subject;
  * run `measure` for the normalization constants, pick the size, the model and thresholds;
  * redraw the reference with the model;
  * draw several different scenes with `draw_style_sample`;
  * run the improvement loop: find the issues (above all an AI feel), change one thing, redraw,
    compare, keep or roll back. It stops after 100 drawings.

  It warns against copying the style of living artists by name and against reusing
  copyrighted images as the reference without the right to use them.
* `prompting`: rules for element and scene prompts:
  * Element prompts describe the appearance: the big facts (colours, build, hair or coat,
    clothes). Backgrounds have no characters.
  * Scene prompts describe only the scene: who is there, what each one does, where, the
    objects that matter, the arrangement. They give no looks and no style words.
  * Name only the elements that are visible, exactly as named, and list them in
    `elements.json`.
  * Board techniques:
    * read the board's earlier scene prompts before writing a new one;
    * vary nearby scenes by viewpoint, distance, arrangement or emphasis;
    * pick an iconic moment for the key art that showcases the main elements.
  * Refusals: retell the same moment by suggestion and mood; avoid violence, gore, sexual
    content, minors in danger, real people and trademarked characters.
  * No colour words when `is_monochrome` is set. No text in images.
  * Props and variants are separate elements or are handled by prompt or sketch.

There are no MCP prompts and no workflow-specific tools: the agent reads the guides and
plans each task itself.
