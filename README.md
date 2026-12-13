# DejaDrewAI

An MCP server that an agent (Claude Code or similar) uses to make image assets of any kind
(storyboards, key art, character sheets, backgrounds, posters, sprites) in which every image
shares the same characters and backgrounds and is drawn in the same style.

The agent writes every prompt, looks at every image, scores it with the templates the server
provides, and decides whether to redraw, edit or roll back. The server keeps the project files,
builds each image request the same way every time, calls the image model through
[OpenRouter](https://openrouter.ai) (its only AI call), normalizes and caches the images, applies
the quality gate, and tracks status, history and spend.

It's BYOK: your OpenRouter key pays for the image model.

## Install

Python 3.11+.

```bash
pip install dejadrew                                          # from PyPI
pip install git+https://github.com/einhornus/deja-drew-ai     # from GitHub
pip install -e .                                              # from a checkout, editable
```

Add it to Claude Code:

```bash
claude mcp add dejadrew -e OPENROUTER_API_KEY=sk-or-... -- python -m dejadrew serve
```

or to any MCP client's config:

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

If the environment has no `OPENROUTER_API_KEY`, the server reads the nearest `.env` at or
above its working directory (see [`.env.example`](.env.example)).

Then ask the agent for what you want, for example "make a 6-scene storyboard of the story in
story.md, in the style in styles/monochrome_sketch".

## Concepts

* **Style**: a folder (`prompt.md`, `model.json`, `size.json`, `normalization.json`,
  `quality.json`, `reference.png`) describing a look in general. Reusable across projects.
* **Project**: a folder holding a copy of the style and everything drawn in it:
  * **elements**: things that recur and must look the same each time, either a `character`
    or a `background`, each with a reference image;
  * optional **key art**: one picture of the main elements together that fixes this
    project's look; drawn after the elements, it becomes the style reference of every scene;
  * **boards** of **scenes**: a scene is one final image, with a prompt, the elements in it,
    an optional sketch and an optional size.
* Every draw takes a seed. Results are cached in `<project>/.dejadrew/cache.sqlite` by the
  exact request and seed, so drawing an earlier seed again is a free rollback.
* `get_status` tells which images are missing, stale (their inputs changed), unscored,
  rejected or blocked, and what the project has cost.

A project on disk:

```
my_project/
  style/                    the project's copy of the style
  elements/<name>/          meta.json, prompt.md, sketch.png?, image.png
  key_art/                  prompt.md, elements.json, sketch.png?, image.png
  boards/<board>/<scene>/   prompt.md, elements.json, sketch.png?, size.json?, image.png
  .dejadrew/cache.sqlite    image cache, draw log, scores, spend
```

## Styles

The repository ships with one ready-made style in [`styles/`](styles):

| Style | Look |
|---|---|
| [`monochrome_sketch`](styles/monochrome_sketch) | delicate graphite pencil sketch on white, naturalist sketchbook style, 1280x720, normalized |

Pass its path to `create_project`, or have the agent build a new one
(`dejadrew://guide/style-creation`).

## Tools

| Group | Tools |
|---|---|
| Style | `get_style`, `create_style`, `measure`, `draw_style_sample` |
| Project | `create_project`, `set_key_art`, `add_element`, `add_board`, `add_scene`, `set_sketch`, `preview_request` |
| Drawing | `draw_key_art`, `draw_element`, `draw_scene`, `edit_key_art`, `edit_element`, `edit_scene`, `normalize` |
| Quality | `check_quality`, `get_status`, `get_history` |

## Agent guides

The full guides are MCP resources that the agent reads. Their source is in
[`dejadrew/rules/`](dejadrew/rules).

| Resource | Content |
|---|---|
| `dejadrew://guide/project` | the framework, hierarchy, order of work, quality loop, status, rollback |
| `dejadrew://guide/prompting` | rules for element, scene and key-art prompts; boards; refusals |
| `dejadrew://guide/quality` | QC templates for the style, elements, technical and scene criteria |
| `dejadrew://guide/style-creation` | how to build a style from one image or a few |

## CLI

```bash
python -m dejadrew serve                 # the MCP server, on stdio
python -m dejadrew measure ref.png       # normalization constants for a style
python -m dejadrew status my_project     # item states and spend
```

The `dejadrew` command does the same as `python -m dejadrew`.

## Repository layout

```
dejadrew/            the package (see docs/architecture.md for each module)
  rules/             agent guides, served as dejadrew://guide/<name>
docs/
  architecture.md    how the server works inside
  spec.md            the design spec: abstractions, formats, tools, QC flow
styles/              ready-made styles to start a project from
build.ps1            build and publish the package
```

## Development

```powershell
python -m venv .venv
.venv\Scripts\pip install -e .
.\build.ps1                    # build dist/ and run twine check
.\build.ps1 -Publish -Test     # upload to TestPyPI; without -Test, to PyPI
```

Bump `__version__` in `dejadrew/__init__.py` before each release. Read
[docs/architecture.md](docs/architecture.md) before changing the code.

## License

MIT, see [LICENSE](LICENSE).
