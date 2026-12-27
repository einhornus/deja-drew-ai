# Architecture

How DejaDrewAI works inside. Read this before changing the code. For what the server must
do, see the [spec](spec.md); for using it, see the [README](../README.md). For what the agent is told, see the guides in
[`dejadrew/rules/`](../dejadrew/rules).

## The split of work

| Who | Does |
|---|---|
| **Agent** (Claude Code or another MCP client) | Writes and edits every prompt. Decides what to draw and when. Looks at each image, scores it with the templates in the `quality` guide, and chooses between a redraw, an edit and a rollback. |
| **Server** (this package) | Keeps the project files. Builds each image request deterministically. Makes the image call and the background removal through OpenRouter, the only AI calls it makes. Normalizes and caches images. Applies the quality gate. Tracks status, history and spend. |

The server keeps no session state: every tool takes a path (a project or a style) and
reads what it needs from disk and from that folder's sqlite database.

## Modules

```
dejadrew/
  __init__.py     __version__
  __main__.py     python -m dejadrew  ->  cli.main
  cli.py          serve | status <project> | key
  server.py       MCP tools and resources (the public surface)
  config.py       OpenRouter key lookup and storage, app name/URL, package paths
  guides.py       reads rules/*.md; the "Judge only" paragraph of each criterion
  prompts.py      warnings about a prompt just written
  style.py        style folder: parse, validate, write, copy
  project.py      project folder: items, targets, size cascade, writers, PNG tags
  request.py      deterministic request assembly and hashing
  sizes.py        the sizes each model can draw, and how to ask for them
  draw.py         draw/edit through the cache, post-process, write PNG
  imagegen.py     one raw HTTP call to OpenRouter
  normalize.py    stroke/tone normalization (pure image maths)
  background.py   background removal
  backdrop.py     what is put behind a transparent image: for references and for scoring
  store.py        sqlite: image cache, draw log, scores, spend
  quality.py      QC criteria, the quality gate, status, history
  rules/*.md      agent guides, served by get_guide and as dejadrew://guide/<name>
  styles/<name>/  ready-made styles, usable by name
```

Dependencies only go downwards in this list:

```
server, cli
  -> prompts -> project, style
  -> draw, quality -> guides -> config
       -> background
       -> request -> project -> style -> normalize, imagegen (is_openai)
       -> store
       -> imagegen -> config, backdrop
```

## Data on disk

### Style folder

```
my_style/
  prompt.md            style paragraph; names no subject
  config.json          every setting, in one flat object:
                       "model", "quality", "max_reference_images", "reference_order",
                       "width", "height", "normalization", "no_text", "bg_removal",
                       "weak_color", "strong_color",
                       "scene_thresholds": {style, elements, technical, scene},
                       "reference_thresholds": {style, elements, description, technical, scene},
                       "scene_attempts", "reference_attempts"
  reference.png        the style in general
  references/          candidate reference images; not read by the code
  samples/             draw_style_sample output, plus versions and a log kept by the agent
  .dejadrew/           database for the samples
```

`style.load` validates everything strictly and raises `ValueError` with the file name on
any problem. `style.write` (the `create_style` tool) fills defaults for whatever is not
given (with `bg_removal` it also cuts out the reference, before it writes anything):
normalization and background removal off, no text,
scene thresholds style/elements/technical/scene 80/80/70/80,
reference thresholds style/elements/description/technical/scene 80/89/89/70/89, 5 scene
attempts, 15 reference attempts,
model `google/gemini-nano-banana-2.1`. OpenAI image models must have a `quality`.

`Style.monochrome` is not a setting: it is read from `reference.png` when first used
(`normalize.is_monochrome`).

Up to 0.3.5 the settings were in `model.json`, `output.json` and `quality.json`, and up to 0.3.4
those of `output.json` in `size.json` and `normalization.json`. `style.read_config` still takes
from those files what `config.json` lacks, and `write_config` moves them over.

### Project folder

```
my_project/
  style/                       copy of the style (without references/, samples/ and .dejadrew/)
  elements/<name>/             meta.json {"type": "character"|"background"}, prompt.md, config.json?, sketch.png?, image.png
  key_art/                     optional: prompt.md, elements.json, config.json?, sketch.png?, image.png
  boards/<board>/config.json   optional overrides for its scenes
  boards/<board>/<scene>/      prompt.md, elements.json, config.json?, sketch.png?, image.png
  .dejadrew/cache.sqlite       image cache, draw log, scores
```

* Names of elements, boards and scenes are slugs: `[a-z0-9_-]+`.
* A **target** is an item's path relative to the project: `key_art`, `elements/<name>`
  or `boards/<board>/<scene>`. `project.item` turns a target into an `Item`
  (target, kind, folder), where kind is `key_art`, `character`, `background` or `scene`.
* **Overrides**: an item folder or a board folder can have a `config.json` with any of the
  style's settings. `project.styled` returns the style with each setting taken from the deepest
  file that has it: item, then board (for a scene), then style. `style.merge` is the rule:
  thresholds merge criterion by criterion, any other value replaces the one above it.
  `request.build`, `draw.py`, `quality.py` and `prompts.py` work with that style, so nothing
  else knows about overrides. Settings that must fit together (a colour pair, an OpenAI model
  and its `quality`) are checked on the merged style, the size and model in `sizes.native`.
* Every `image.png` written by the server carries PNG text chunks: `input_hash`, `seed`
  `normalized` and `bg_removed` (`1` or `0`).

### Database (`store.py`)

`<root>/.dejadrew/cache.sqlite`, where root is the project folder (or the style folder,
for samples):

| Table | Content |
|---|---|
| `images` | cache key -> raw model bytes (before background removal and normalization) |
| `draws` | one row per draw, edit or restore call: target, kind (`draw`, `edit`, `sample`, `restore`), seed, cache key, input hash, prompt, instruction, time, cost, cached, status (`ok`/`blocked`), message |
| `cutouts` | hash of an image -> its cut-out, as the removal model returned it, and what that cost |
| `scores` | the agent's scores of one image (target, seed, input hash), and whether they passed |

Cost is `0` for a cache hit and `null` when OpenRouter did not report it. A draw returns its
cost plus that of its background removal; its row in `draws` holds only the first. The spend
adds up both tables.

## Drawing an item

`draw.draw(project, target, seed, instruction=None)`, used by every `draw_*` and `edit_*`
tool:

1. Load the project style and resolve the target.
2. For a scene, refuse if the project has `key_art/prompt.md` but no `key_art/image.png`.
   Elements and the key art are never refused: they do not use the key art.
3. Build the request (`request.build`, below).
4. Look the cache key up in `images`. On a miss, take the lock of that key
   (`Store.drawing`), look again, then call `imagegen.generate` and store the raw bytes. A
   client that gave up on a slow draw can repeat the call: it waits for the first one and
   takes its image, in the same or another process. The operating system drops the lock
   when its process ends. The same edit asked for twice in a row is one edit
   (`_repeated_edit`). Log the draw either way.
5. If the model refused (`ImageGenError.blocked`), log a `blocked` draw and return
   `{"status": "blocked", ...}`. Other image errors propagate and become tool errors.
6. With the item's output settings (`draw._post`): remove the background if `bg_removal` is
   on, normalize to the look measured from the style's
   `reference.png` if `normalization` is on, tag and write `image.png` (atomic replace). The
   image is never resized or cropped: one that is not of the size asked for is kept, with a `size_note`.
7. Return the result (draw number, cost, cached, path, seed, attempt number and limit, and
   from `quality.brief` the criteria to score, each with what to judge) and the PNG the tool returns inline: the saved image, or for one with a
   removed background the opaque picture of `backdrop.sheet`.

`image.png` is always the latest draw or edit of its target. Older versions live in the
cache. `draw.restore` (the `restore_image` tool) writes one back from its row in `draws`,
without drawing it again. Drawing the seed again would not do for an edit: its request holds
the image it edited.

## Request assembly (`request.py`)

The agent writes only the content (`prompt.md`, and the instruction of an edit). The rest
is fixed in code, so the same inputs always give the same request.

**Images**, grouped and attached in the style's `reference_order`:

| Group | Image |
|---|---|
| `style` | for a scene, `key_art/image.png` once drawn; otherwise (elements, the key art, a scene of a project without key art) `style/reference.png` |
| `background` | `image.png` of each background element listed in the `elements.json` of the scene or the key art |
| `character` | `image.png` of each character element listed in the `elements.json` of the scene or the key art |
| `sketch` | the item's own `sketch.png` |

For an edit, the current `image.png` is attached first, before the groups. A request with
more images than `max_reference_images`, or than the model takes (`sizes.max_references`), is an error that lists the images. Nothing is
dropped silently.

**Parts**: the message interleaves text blocks and images (`Request.parts`), so each image
comes right after the text that says what it is:

1. for each image, in attach order, a text block `# Reference image N of M: <title>` with
   a note on what it is for (`STYLE_REF`, `ELEMENT_NOTES`, `SKETCH_REF`, `EDIT_REF`; an
   element's title names its kind with `KIND_WORDS`, a background as a "place"),
   then the image; the first block opens with one intro line, every later block (the
   final one too) with a `---` line that closes off the image before it;
2. one last text block: `# Rules` (`RULES` unless `no_text` is false, then `TYPE_RULES` for the kind; the key art
   uses the scene rules), `# Artistic style` and `style/prompt.md`, then the content:
   the item's `prompt.md` under a heading for its kind (`# Scene to draw` for a scene and
   the key art), plus `# Change to make in reference image 1` and the instruction, for an
   edit.

`request.render` (and `Request.text`) renders the parts as one string with `[image N: path]` where each image
goes; `preview_request` shows that (with `instruction`, the edit request).

`imagegen.message_content` refuses a request whose layout is broken (an image without a
text block right before it, or no text at the end), so every drawing tool, which all go
through `draw._generate`, sends this layout or nothing.

**Hashes**:

* `input_hash`: model, quality, the parts (text, and image bytes in place) *without* the
  edit, and the size.
  No seed. It identifies what an item is drawn from, and drives `stale`.
* `cache_key(seed)`: the same over the final request (with the edit), plus the seed. It
  is the key of the `images` cache.

Any change to `RULES`, `TYPE_RULES`, the reference titles and notes, `_parts` or
`_content` changes every hash: every
existing image becomes stale and the cache misses. Change them only on purpose. The
current wording was chosen by trial runs of `tests/test_drawing` (`runs/log.md`).

`preview_request` returns the assembled request without drawing.

## Image call (`imagegen.py`)

One `POST https://openrouter.ai/api/v1/chat/completions` with httpx: the images as
one user message whose content is the parts in order (text blocks, and images as
base64 data URLs), `modalities` (image and text for Google and OpenAI, image only for the rest: `imagegen.modalities`),
`image_config.aspect_ratio` and, when it is not the model's default, `image_config.image_size`
(both from `sizes.native`; the chat endpoint ignores `size` and `resolution`),
the seed, and `usage.include` to get the cost. `quality` is sent only to OpenAI models.
The image comes from `message.images[0]`. The key check, the headers and the error handling are in
`post`, which `background.py` uses too.

`ImageGenError.blocked` is true for HTTP 400/403/451, for an error object with one of
those codes, and for a response with no image. Rewording the prompt may help in those
cases. Auth, credit, rate-limit and server errors are not blocked.

**Requests that are too big.** Providers cap the size of a request, and their answer may not say so
(Seedream: 400 "Unsupported image URL scheme"). So any 400 or 413 to a request with more than
`COMPACT_BYTES` of images is followed by one more try with `compact` copies: JPEG at full size, else
the largest common side that fits. Only the copies sent change, not the files, the hashes or the cache
key. A moderation refusal of a large request is therefore asked twice; refusals are not billed. A 413
that remains is a tool error, not `blocked`.

The key comes from `OPENROUTER_API_KEY`, else the nearest `.env` at or above the working
directory, else `~/.dejadrew/.env`, which `dejadrew key` writes (`config.api_key`). An empty
value, or a `${...}` a client left unfilled, counts as missing.

## Normalization (`normalize.py`)

Optional post-processing that pulls every image toward the measured look of the style
(stroke width, line darkness, wash tone), so images drawn on different days match. The
module docstring explains the algorithm. Entry points:

* `measure(path)`: the target look (stroke width, line and wash values) of a reference drawing.
  `draw.py` calls it on the style's `reference.png` for every image it normalizes (about
  0.2 s) and stores nothing. It also calls it before a draw, so a reference with too few
  strokes fails before the model is paid;
* `apply_image(img, style, monochrome=...)`: used by `draw._post`. An RGBA image is a cut-out: it is
  restyled as it looks on white, with white as the known paper (nothing is estimated from the
  corners, so a dark subject is never inverted), and keeps its alpha exactly. The outline is not
  thinned from outside, which would leave a white halo;
* `is_cut_out(img)`: whether over 1% of an image is fully transparent;
* `is_monochrome(path)`: whether an image has no colour, the tint of toned paper aside. It
  decides between gray and colour normalization, and the colour-word warnings.

The strengths and limits (the other `DrawingStyle` fields) are constants in the code, the
same for every style.

## Background removal (`background.py`)

`remove(img, db)` takes the RGB image as the model drew it and returns an RGBA image of the
same size and the cost. `draw._post` calls it first when `bg_removal` is on, so normalization
measures and changes the subject only, and a new reference or a changed look never pays for the
removal again. `style.write` calls it on the reference, so the target look is measured from a
cut-out too. It sends the image to
`recraft/remove-background` through OpenRouter (`POST /api/v1/images`, one image, no prompt,
$0.01 each, about 2 s). The model keeps the main subject and clears the rest, so lettering, ground
and scenery go too. It keeps the colours of what stays.

* Cut-outs are kept in the `cutouts` table under the hash of the image sent, so a repeated draw or
  `restore_image` does not pay again. `Store.drawing` locks the key, as for a draw.
* `_clean` makes almost clear pixels fully clear and almost solid ones solid (the model leaves
  a faint residue), and turns cleared pixels white.
* The model takes sides of at least 256 px and at most 16.8 megapixels. Another size is an error (`check_size`), before the image model is paid.
* When the call fails, the draw is a tool error and no image is written. The drawing is already
  in `images`, so the same call again pays only for the removal.
* `tests/test_background/test.py` cuts out forty hard images (fine hair, transparent, holes, low
  contrast) into sheets to judge by eye.
* **No model is sent transparency.** Models and clients disagree on what is behind a clear
  pixel: white, black, or the colour stored in it. `backdrop.py` holds what is put
  there instead. `imagegen._data_url` sends references on the `weak_color` of the item being
  drawn. `backdrop.sheet` gives the agent an opaque picture with the image twice, on `weak_color`
  and on `strong_color`; the result's `view` explains it. The `view_image` tool (`draw.view`) makes
  the same picture of any image file, such as the transparent ones in `against`. In the saved
  file, cleared pixels are stored as white (`whiten`), whatever the settings.
* `request._hash` counts `weak_color` for each transparent image, unless it is white. So a change
  of it redraws what it reaches and nothing else, and images drawn before the setting existed
  are not stale.
* The defaults come from `tests/test_backdrops` (68 draws, two models) and the `fine` and `scene`
  cases of `tests/test_rules`. When the prompt names a background, white, two grays and
  `checkboard` gave the same results; when it names none, the image model copies a plain
  `weak_color` as its background, so white gives a clean white one. Agents found small cut-out
  flaws equally well on every pair of colours tried.

The `normalize` tool runs the same two steps on an imported image; one that is a cut-out already
is not sent for removal. The `normalized=1` and
`bg_removed=1` tags keep a step from running twice.

## Guides and prompt warnings (`guides.py`, `prompts.py`)

`rules/*.md` is the only place the drawing rules are written. The agent gets them with
`get_guide`, because not every client lets the model open resources; `dejadrew://guide/<name>`
serves the same text. `project` is the core, read first; `prompting` and `quality` are read
before the first prompt and the first score. Results repeat what matters at that moment:
`quality.brief` takes each criterion's "Judge only" paragraph from the guide, so keep one in
every criterion's section.

`set_key_art`, `add_element` and `add_scene` return `warnings` from `prompts.warnings`. They
are guesses made from words, so they never block.

## Claude Code plugin

The repository root is the plugin, so the server code is inside it and both always have the same
version. `.claude-plugin/plugin.json` starts the server with `uv run --project
${CLAUDE_PLUGIN_ROOT} --frozen`: uv builds a `.venv` inside the installed copy from `uv.lock`, and
the working directory stays the user's. `.claude-plugin/marketplace.json` lists the plugin, so
the GitHub repository can be installed from directly.

`skills/dejadrew/SKILL.md` holds the `project` guide, so the core rules need no call.
`scripts/plugin.py` generates it and adds the setup help. Its description also mentions a server
that failed to connect: without that, Claude does not open the skill when uv is missing and
never sees how to repair it.

## Quality gate (`quality.py`)

The agent scores; the server only compares the scores with the thresholds in
`config.json`: the style's, or those the board or the item overrides.

Criteria per kind, in scoring order. Scenes take their thresholds from
`scene_thresholds`; the reference items (elements and key art), which every scene is
drawn from, from the stricter `reference_thresholds` (`Style.thresholds(kind)`); a
criterion with a `null` threshold is skipped:

| Kind | Criteria | Compared against |
|---|---|---|
| scene | style, elements (if it has any), technical, scene | style image; element images; -; prompt.md |
| character / background | style, description, technical | style image; its own prompt.md; - |
| key art | style, elements, technical, scene | style/reference.png; element images; -; prompt.md |

`check_quality(target, seed, scores)`:

* validates the scores (only the criteria that apply). Each is a `CriterionScore`:
  `reasoning`, `deviations` (each `minor`, `major` or `critical`) and `score`, in that
  order, so the reasoning drives the score; a score sent before its reasoning is refused.
  The score must lie in the band its deviations set (`quality.band`: none 95-100, 1-2
  minor 85-94, 3+ minor 70-84, 1 major 50-69, 2+ major 25-49, any critical 0-24), which
  keeps scores on one scale. A failed criterion may be sent alone; to accept, every
  criterion must be scored;
* finds the input hash of the draw at that seed, and stores the scores;
* computes the **round**: the scores since the last accepted image. `accept` closes the
  round;
* when a round reaches `scene_attempts` (or `reference_attempts` for elements and key
  art; `Style.attempt_limit(kind)`) without an accept,
  returns `stop` and `best_draw`, the attempt with the highest geometric mean. The agent
  passes it to `restore_image`;
* otherwise, when not accepted, returns in `next` whether to redraw or edit.

## Status (`quality.status`)

Every item gets one state, checked in this order:

| State | Meaning |
|---|---|
| `missing` | no `image.png` |
| `blocked` | no `image.png`, and the last draw was refused |
| `stale` | the `input_hash` tag differs from the hash of the request built now (prompt, sketch, model, size, key art, an element image or the style changed), or the request cannot be built |
| `ok` | no criteria apply (every threshold is null) |
| `unscored` | no scores for this seed and input hash |
| `rejected` | scored and not accepted |
| `ok` | scored and accepted |

`get_history` lists every draw of a target with its prompt, scores and cost.
`get_status` also returns the spend for the whole project.

## Errors

In `server.py`, every tool goes through the `tool()` decorator, which turns expected
failures (`ValueError`, `OSError`, `ImageGenError`, `sqlite3.Error`) into MCP
`ToolError`s with a readable message. The agent is meant to act on these messages, so
they say what to do next ("Run draw_key_art first", "Add it with add_element"). A
moderation refusal is not an error: it is a normal result with `status: blocked`.

## Changing things safely

* Tool docstrings and `description=` strings in `server.py` are what the agent reads. Keep
  them in sync with `rules/*.md`.
* Text in `request.py` is part of every hash (see above).
* The style and project formats are validated strictly. If you add a setting, add it
  to `Style`, `CONFIG_KEYS`, `DEFAULTS` and `_setting` in `style.py`; the overrides then work by themselves. Update `rules/style-creation.md`.
* Run `tests/test_offline/test.py` after every change. It also fails when the request text
  changed. After changing the guides or tool descriptions, compare `tests/test_rules` before
  and after: it runs Claude Code and measures which guides it reads, the faults in its
  prompts and its verdicts on images with planted flaws.
* Everything except the image call and the background removal runs offline: check request
  assembly with `preview_request`, and drawing by putting bytes in the `images` table
  under the expected cache key.
