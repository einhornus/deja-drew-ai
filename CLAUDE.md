# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

DejaDrewAI (`dejadrew` package) is an MCP server (Python MCP SDK 2.x, stdio) that an agent uses to draw consistent image assets in one style. The agent writes prompts and scores images; the server keeps project folders, builds image requests deterministically, calls the image model through OpenRouter (its only AI call), normalizes, caches, applies the quality gate and tracks status/spend. Docs: `README.md` (users), `docs/architecture.md` (how the code works, read before changing it), `dejadrew/rules/*.md` (agent-facing guides, served by the `get_guide` tool and as `dejadrew://guide/<name>` resources). `dejadrew/styles/` holds ready-made styles, packaged and usable by name. `docs/spec.md` is the design spec (what the server must do).

## Commands

```powershell
pip install -e .                          # editable install (a .venv exists at the repo root)
python -m dejadrew serve                  # MCP server on stdio; needs OPENROUTER_API_KEY to draw
python -m dejadrew measure ref.png        # normalization constants for a style
python -m dejadrew status <project>       # item states and spend
python -m dejadrew key                    # store the OpenRouter key in ~/.dejadrew/.env
python tests/test_offline/test.py         # offline checks; run after every change
python tests/test_rules/test.py --label X # does Claude Code follow the guides? uses Claude usage, no image credit
.\build.ps1                               # build + twine check dist/; -Publish [-Test] uploads to (Test)PyPI
```

There is no linter config. After changing `rules/*.md` or tool descriptions, compare `test_rules` results before and after. Everything except the image call runs offline: verify request assembly with `preview_request`, and drawing by pre-seeding the cache. A real draw costs OpenRouter credit.

The repository root is also a Claude Code plugin (`.claude-plugin/`, `skills/`, `uv.lock`). `skills/dejadrew/SKILL.md` is generated: after changing `rules/project.md` run `python scripts/plugin.py build`; `check` verifies the skill, versions and lock file.

Before each release bump the version in both `dejadrew/__init__.py` and `.claude-plugin/plugin.json`.

## Architecture

- `server.py`: tool and resource registration. Tools take the project path first and keep no state. Expected failures (`ValueError`, `OSError`, `ImageGenError`, sqlite) become `ToolError`s; a moderation refusal is not an error but `{"status": "blocked"}`.
- `style.py`: parses and validates a style folder strictly (`prompt.md`, `model.json`, `size.json`, `normalization.json`, `quality.json`, `reference.png`).
- `project.py`: folder layout, targets (`key_art`, `elements/<name>`, `boards/<board>/<scene>`), the size cascade (scene > board > style), writers, PNG tag reader.
- `request.py`: deterministic request assembly (labelled reference images in the style's `reference_order`, rules, type rules, style paragraph, content last). `input_hash` (no seed, no edit) drives `stale`; `cache_key(seed)` drives the cache. Changing any rule text there makes every existing image stale.
- `guides.py`: the guides (`rules/*.md`, the only place rules are written) and the per-criterion "Judge only" paragraphs draws return.
- `prompts.py`: warnings about a prompt just written (unnamed or unlisted elements, style, colour and text words). They never block.
- `draw.py`: cache lookup, `restore` (any earlier draw or edit, free), `imagegen.generate`, crop, normalize/transparent, PNG text chunks (`input_hash`, `seed`, `normalized`).
- `store.py`: `<root>/.dejadrew/cache.sqlite` (`images`, `draws`, `scores`, `spend` view). Style samples use a store in the style folder. `drawing(key)` is a cross-process lock, so a repeated call never pays twice.
- `quality.py`: criteria per item kind, the deterministic `check_quality` gate (attempt rounds, `best_draw` by geometric mean), `get_status`, `get_history`.
- `imagegen.py`: raw httpx call to OpenRouter chat-completions reading `message.images` and `usage.cost`. OpenAI image models require `quality`.
- `normalize.py`: stroke/tone normalization (`DrawingStyle`, `measure`) plus `make_transparent`.
