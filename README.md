# DejaDrewAI

An MCP server that an agent (Claude Code or similar) uses to make image assets of any kind
(storyboards, key art, character sheets, backgrounds, posters, sprites) in which every image
shares the same characters and backgrounds and is drawn in the same style.

The agent writes every prompt, looks at every image, scores it with the templates the server
provides, and decides whether to redraw, edit or roll back. The server keeps the project files,
builds each image request the same way every time, calls the image model through
[OpenRouter](https://openrouter.ai) (which also removes backgrounds, its only other AI call), normalizes and caches the images, applies
the quality gate, and tracks status, history and spend.

It's BYOK: your OpenRouter key pays for the image model and for background removal.

## Install

### Claude Code

You need [uv](https://docs.astral.sh/uv/getting-started/installation/), which fetches Python and the
libraries by itself. Then, in a terminal:

```bash
claude plugin install dejadrew --marketplace einhornus/deja-drew-ai
```

or inside Claude Code:

```
/plugin install dejadrew --marketplace einhornus/deja-drew-ai
```

Start a new session and ask for what you want, for example "make a 6-scene storyboard of the story
in story.md, in the monochrome_sketch style". The first start downloads about 130 MB. If the server
does not come up, say so to Claude: the plugin tells it how to repair the setup, uv included.

To draw, the plugin needs your OpenRouter key. The first draw without one prints the command that
stores it; run that in your own terminal. You can also set it with
`/plugin configure dejadrew@deja-drew-ai`. Do not paste the key into the chat.

Update and remove (an update takes both commands):

```bash
claude plugin marketplace update deja-drew-ai
claude plugin update dejadrew@deja-drew-ai

claude plugin uninstall dejadrew@deja-drew-ai
```

### Any other MCP client

Python 3.11+.

```bash
pip install https://github.com/einhornus/deja-drew-ai/archive/refs/heads/main.zip    # or, from a checkout: pip install -e .
```

Then add the server to the client's config:

```json
{
  "mcpServers": {
    "dejadrew": {
      "command": "python",
      "args": ["-m", "dejadrew", "serve"],
      "env": { "OPENROUTER_API_KEY": "sk-or-..." }
    }
  }
}
```

### The key

Instead of putting the key in a config, you can store it once for every agent on the machine:

```bash
dejadrew key        # asks for the key without showing it, writes ~/.dejadrew/.env
```

The server looks in `OPENROUTER_API_KEY`, then in the nearest `.env` at or above its working
directory (see [`.env.example`](.env.example)), then in `~/.dejadrew/.env`.

### Privacy

A draw sends its prompt and reference images to OpenRouter, under your key, and from there to the
image model you chose. DejaDrew sends nothing else: projects, scores and the image cache stay on
disk. Your agent looks at the images to score them, so its own provider sees them too.

## Concepts

* **Style**: a folder (`prompt.md`, `config.json`, `reference.png`) describing a look in general. Reusable across projects.
* **Project**: a folder holding a copy of the style and everything drawn in it:
  * **elements**: things that recur and must look the same each time, either a `character`
    or a `background`, each with a reference image;
  * optional **key art**: one picture of the main elements together that fixes this
    project's look; drawn after the elements, it becomes the style reference of every scene;
  * **boards** of **scenes**: a scene is one final image, with a prompt, the elements in it,
    an optional sketch and optional settings of its own.
* Every draw takes a seed. Results are cached in `<project>/.dejadrew/cache.sqlite` by the
  exact request and seed, and `restore_image` brings any earlier draw or edit back for free.
* `get_status` tells which images are missing, stale (their inputs changed), unscored,
  rejected or blocked, and what the project has cost.

A project on disk:

```
my_project/
  style/                    the project's copy of the style
  elements/<name>/          meta.json, prompt.md, config.json?, sketch.png?, image.png
  key_art/                  prompt.md, elements.json, config.json?, sketch.png?, image.png
  boards/<board>/           config.json?
    <scene>/                prompt.md, elements.json, config.json?, sketch.png?, image.png
  .dejadrew/cache.sqlite    image cache, draw log, scores, spend
```

`config.json` holds every setting:

| Setting | Effect |
|---|---|
| `model`, `quality` | the image model, and its quality level (OpenAI models only, else `null`) |
| `max_reference_images`, `reference_order` | how many images a request may attach, and in what order |
| `width`, `height` | the exact size of the image: one the model can draw (see [MODELS.md](MODELS.md)), because nothing is ever resized or cropped; another size is an error |
| `normalization` | pull stroke width and tones toward the style's `reference.png` |
| `no_text` | forbid text in the image |
| `bg_removal` | make the background transparent, for sprites, icons and stickers, with a model that costs about $0.01 per image; runs before normalization |
| `weak_color` | what a transparent image is sent on as a reference, and the first panel it is scored from: a colour or `checkboard`; default `white` |
| `strong_color` | the second panel it is scored from, where cut-out mistakes show: a colour the subject does not have; default `magenta` |
| `scene_thresholds`, `reference_thresholds` | the score each criterion needs, for scenes and for elements and key art; `null` skips a criterion |
| `scene_attempts`, `reference_attempts` | how many attempts before the best one is taken |

The style's file sets them all. A board, a scene, an element or the key art can have its own
`config.json` with only the settings it changes, whichever they are; the deepest one wins, setting
by setting (thresholds criterion by criterion), and the rest stay as they are.

Up to 0.3.5 these settings were in `model.json`, `output.json` and `quality.json`. Styles and
projects that still have those files work: what `config.json` lacks is read from them.

## Styles

The package comes with four ready-made styles, in [`dejadrew/styles/`](dejadrew/styles):

| Style | Look |
|---|---|
| [`middle_english_painted_margins`](dejadrew/styles/middle_english_painted_margins) | margin painting from an English psalter of about 1330: fine brown pen, worn body colour on bare vellum, odd sideways-looking people and one curling vine, 1248x832 |
| [`monochrome_sketch`](dejadrew/styles/monochrome_sketch) | delicate graphite pencil sketch on white, naturalist sketchbook style, 1376x768, normalized |
| [`old_english_stitched_frieze`](dejadrew/styles/old_english_stitched_frieze) | embroidered frieze on bare linen after the Bayeux Tapestry: smooth flat shapes in navy, tan and brick red, no borders or lettering, 1344x756 |
| [`soviet_poster`](dejadrew/styles/soviet_poster) | Soviet agitation poster of the 1920s-30s: flat black and vermilion on cream paper, brush contours, heavy hand-cut Russian slogans (text allowed; a scene that quotes none gets a short one), 848x1264 |

Pass its name to `create_project`, or have the agent build a new one (the `style-creation` guide).

## Tools

| Group | Tools |
|---|---|
| Guides | `get_guide` |
| Style | `list_styles`, `get_style`, `create_style`, `draw_style_sample` |
| Project | `create_project`, `set_key_art`, `add_element`, `add_board`, `add_scene`, `set_sketch`, `preview_request` |
| Drawing | `draw_key_art`, `draw_element`, `draw_scene`, `edit_key_art`, `edit_element`, `edit_scene`, `restore_image`, `normalize` |
| Quality | `view_image`, `check_quality`, `get_status`, `get_history` |

## Agent guides

The agent reads the full guides with the `get_guide` tool. Clients that support MCP resources can
also open them as `dejadrew://guide/<name>`. Their source is in [`dejadrew/rules/`](dejadrew/rules).

| Guide | Content |
|---|---|
| `project` | how a project works, key rules, order of work, quality loop |
| `prompting` | rules for element, scene and key-art prompts; boards; refusals |
| `quality` | QC templates for the style, elements, technical and scene criteria |
| `style-creation` | how to build a style from one image or a few |
| `reference` | folder layout, cache and rollback, status meanings, common tasks |

## CLI

```bash
python -m dejadrew serve                 # the MCP server, on stdio
python -m dejadrew status my_project     # item states and spend
python -m dejadrew key                   # store the OpenRouter key
```

The `dejadrew` command does the same as `python -m dejadrew`.

## Repository layout

```
dejadrew/            the package (see docs/architecture.md for each module)
  rules/             agent guides, served by get_guide
  styles/            ready-made styles, usable by name
MODELS.md            the image models that work, with sizes and prices
docs/
  architecture.md    how the server works inside
  spec.md            the design spec: abstractions, formats, tools, QC flow
tests/
  test_offline/      checks everything but the model calls; free
  test_rules/        runs Claude Code to see whether it follows the guides; uses Claude usage
  test_drawing/      draws one scene three times with every supported model, to compare models and request wordings; costs about $7
  test_normalization/  normalizes ten near-style images per ready-made style into before/after sheets; free
  test_background/   removes the background of forty tricky photos and paintings into before/after sheets; costs about $0.40
  test_backdrops/    draws from cut-out references on four backdrops, to compare values of weak_color; costs about $5.80
.claude-plugin/      the Claude Code plugin and the marketplace that lists it
skills/dejadrew/     the plugin's skill, generated from dejadrew/rules/project.md
scripts/plugin.py    generates the skill, checks versions and uv.lock
build.ps1            build and publish the package
```

## Development

```powershell
python -m venv .venv
.venv\Scripts\pip install -e .
.\build.ps1                    # build dist/ and run twine check
.\build.ps1 -Publish -Test     # upload to TestPyPI; without -Test, to PyPI
```

```powershell
.venv\Scripts\python tests\test_offline\test.py    # run after every change
```

For a release, change the version in both `dejadrew/__init__.py` and `.claude-plugin/plugin.json`
(plugin users get an update only when it changes), run `uv lock` after a dependency change, then:

```powershell
.venv\Scripts\python scripts\plugin.py build
.venv\Scripts\python scripts\plugin.py check
```
 Read
[docs/architecture.md](docs/architecture.md) before changing the code.

## License

MIT, see [LICENSE](LICENSE).
