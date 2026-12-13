"""The DejaDrew MCP server (stdio).

The agent writes every prompt, looks at every image and scores it. The
server keeps the project files, builds each image request
deterministically, makes the image call (its only AI call), normalizes,
caches, applies the quality gate, and tracks status, history and spend.
"""

from __future__ import annotations

import functools
import sqlite3
from pathlib import Path

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from . import __version__, draw as drawing, normalize as norm, quality, request
from . import project as projects
from . import style as styles
from .config import RULES_DIR
from .imagegen import ImageGenError

GUIDES = {
    "project": "The framework: hierarchy, targets, order of work, status and rollback. Read first.",
    "prompting": "Rules for key art, element and scene prompts, board techniques and refusals.",
    "quality": "QC templates, one per criterion, and the scores shape check_quality expects.",
    "style-creation": "How to build a style folder from one or a few images.",
}

mcp = MCPServer(
    "dejadrew",
    version=__version__,
    instructions=(
        "DejaDrew draws consistent image assets (storyboards, key art, character sheets, "
        "backgrounds, sprites) in one style. Before using the tools, read the resource "
        "dejadrew://guide/project, then dejadrew://guide/prompting before writing prompts and "
        "dejadrew://guide/quality before scoring images."
    ),
)


def _guide(name: str):
    """A resource reader for rules/<name>.md."""
    def read() -> str:
        return (RULES_DIR / f"{name}.md").read_text(encoding="utf-8")

    return read


for _name, _description in GUIDES.items():
    mcp.resource(f"dejadrew://guide/{_name}", name=f"guide-{_name}", description=_description,
                 mime_type="text/markdown")(_guide(_name))


def tool(structured: bool | None = None, description: str | None = None):
    """Register a tool; expected failures become tool errors the agent can read."""

    def wrap(fn):
        @functools.wraps(fn)
        def run(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except (ValueError, OSError, ImageGenError, sqlite3.Error) as exc:
                raise ToolError(str(exc)) from exc

        return mcp.tool(description=description, structured_output=structured)(run)

    return wrap


def _drawn(result: dict, png: bytes | None) -> list:
    """Tool content for a draw: the JSON result, then the image when there is one."""
    return [result] if png is None else [result, Image(data=png, format="png")]


# --- style -------------------------------------------------------------------

@tool()
def get_style(style_path: str) -> dict:
    """Return the parsed, validated style folder (prompt, model, size, normalization, quality, reference).
    Works on a project's copy too: <project>/style. See dejadrew://guide/style-creation."""
    return styles.load(style_path).describe()


@tool()
def create_style(
    path: str,
    prompt: str,
    width: int,
    height: int,
    model: str,
    quality: str | None,
    reference_image: str,
    normalization: dict | None = None,
    quality_rules: dict | None = None,
) -> dict:
    """Write and validate a style folder. `prompt` is the style paragraph and names no subject.
    `quality` (low|medium|high|auto) is required for OpenAI image models, else null.
    `reference_image` is copied to reference.png. `normalization` takes the keys `measure` returns plus
    enabled, is_monochrome, transparent, no_text (default true: the request forbids text in images);
    `quality_rules` takes
    scene_thresholds, reference_thresholds, scene_attempts, reference_attempts.
    Missing settings get defaults (normalization disabled). Follow dejadrew://guide/style-creation."""
    return styles.write(path, prompt, width, height, model, quality, reference_image, normalization,
                        quality_rules).describe()


@tool()
def measure(image_path: str) -> dict:
    """Measure normalization constants (stroke_width, line_values, wash_values, ref_width) and a
    monochrome guess from a reference image, for normalization.json. See dejadrew://guide/style-creation."""
    path = Path(image_path).expanduser()
    return {**styles.measured(norm.measure(path)), "is_monochrome": norm.guess_monochrome(path)}


@tool(structured=False)
def draw_style_sample(style_path: str, subject: str, seed: int) -> list:
    """Draw a test subject in the style into <style>/samples/, to try a style before using it.
    Returns the image inline. See dejadrew://guide/style-creation."""
    return _drawn(*drawing.sample(style_path, subject, seed))


# --- project and items -------------------------------------------------------

@tool()
def create_project(path: str, style_path: str) -> dict:
    """Create a project folder: copies the style into <path>/style and creates the folders.
    Read dejadrew://guide/project for the hierarchy and the order of work."""
    return {"status": "ok", **projects.summary(projects.create(path, style_path))}


@tool()
def set_key_art(project: str, prompt: str, elements: list[str]) -> dict:
    """Write key_art/prompt.md and elements.json: the scene the project's key art shows and the
    elements in it (at least one, each already added). Draws nothing. Draw it once those elements are
    accepted; once it exists, scenes refuse to draw until it is drawn. See dejadrew://guide/prompting."""
    it = projects.set_key_art(projects.root(project), prompt, elements)
    return {"status": "ok", "target": it.target, "path": str(it.prompt_file)}


@tool()
def add_element(project: str, name: str, type: str, prompt: str) -> dict:
    """Add or update an element. `name` is a slug; `type` is character or background; `prompt` is its
    appearance (no pose, action or style). Draws nothing. See dejadrew://guide/prompting."""
    it = projects.add_element(projects.root(project), name, type, prompt)
    return {"status": "ok", "target": it.target, "path": str(it.dir)}


@tool()
def add_board(project: str, name: str, width: int | None = None, height: int | None = None) -> dict:
    """Create a board folder (a named group of scenes). A size, when given, overrides the style size
    for its scenes."""
    folder = projects.add_board(projects.root(project), name, width, height)
    return {"status": "ok", "path": str(folder)}


@tool()
def add_scene(
    project: str,
    board: str,
    scene: str,
    prompt: str,
    elements: list[str],
    width: int | None = None,
    height: int | None = None,
) -> dict:
    """Add or update a scene: its prompt (the scene only: who, doing what, where; no looks, no style)
    and the elements visible in it. A size, when given, overrides the board and style size.
    Draws nothing. See dejadrew://guide/prompting."""
    it = projects.add_scene(projects.root(project), board, scene, prompt, elements, width, height)
    return {"status": "ok", "target": it.target, "path": str(it.dir)}


@tool()
def set_sketch(project: str, target: str, image_path: str) -> dict:
    """Copy an image to <target>/sketch.png, a composition guide for that item. An empty image_path
    removes the sketch. target: key_art, elements/<name> or boards/<board>/<scene>."""
    path = projects.set_sketch(projects.root(project), target, image_path)
    return {"status": "ok", "sketch": str(path) if path else None}


@tool()
def preview_request(project: str, target: str, instruction: str | None = None) -> dict:
    """Return the assembled request for a target (text with each image where it is attached, images in
    order, size, model) without drawing. With `instruction`, the request an edit would send."""
    root = projects.root(project)
    style = styles.load(root / "style")
    return {"status": "ok", **request.build(root, style, projects.item(root, target), instruction).describe()}


# --- drawing -----------------------------------------------------------------

_DRAW_NOTE = (
    " Returns the image inline, its path, the seed, the attempt number, and the QC criteria to score "
    "with dejadrew://guide/quality, then call check_quality. A refusal returns status blocked: reword "
    "the prompt (dejadrew://guide/prompting) and draw again. The same inputs and seed come back from "
    "the cache for free."
)


@tool(structured=False, description="Draw key_art/image.png, the style reference of every scene, with its "
      "elements' images attached." + _DRAW_NOTE)
def draw_key_art(project: str, seed: int) -> list:
    return _drawn(*drawing.draw(project, "key_art", seed))


@tool(structured=False, description="Draw the element's image.png (a character sheet or an empty background)."
      + _DRAW_NOTE)
def draw_element(project: str, name: str, seed: int) -> list:
    return _drawn(*drawing.draw(project, f"elements/{name}", seed))


@tool(structured=False, description="Draw the scene's image.png with its elements' images attached." + _DRAW_NOTE)
def draw_scene(project: str, board: str, scene: str, seed: int) -> list:
    return _drawn(*drawing.draw(project, f"boards/{board}/{scene}", seed))


_EDIT = ("Image-to-image: change the {}'s current image.png by `instruction`, with the same references. "
         "Use it for a local fix; redraw (maybe with a reworded prompt) for a broad one.")


@tool(structured=False, description=_EDIT.format("key art") + _DRAW_NOTE)
def edit_key_art(project: str, instruction: str, seed: int) -> list:
    return _drawn(*drawing.draw(project, "key_art", seed, instruction))


@tool(structured=False, description=_EDIT.format("element") + _DRAW_NOTE)
def edit_element(project: str, name: str, instruction: str, seed: int) -> list:
    return _drawn(*drawing.draw(project, f"elements/{name}", seed, instruction))


@tool(structured=False, description=_EDIT.format("scene") + _DRAW_NOTE)
def edit_scene(project: str, board: str, scene: str, instruction: str, seed: int) -> list:
    return _drawn(*drawing.draw(project, f"boards/{board}/{scene}", seed, instruction))


@tool()
def normalize(project: str, image_path: str) -> dict:
    """Normalize an image the server did not draw (imported artwork), in place, with the project
    style's normalization.json. An image already normalized is left alone."""
    return drawing.normalize_file(project, image_path)


# --- quality and status ------------------------------------------------------

@tool()
def check_quality(project: str, target: str, seed: int, scores: dict[str, quality.CriterionScore]) -> dict:
    """Deterministic quality gate. `scores` is {criterion: {"reasoning", "deviations", "score"}}, written
    in that order and scored with the rubric in dejadrew://guide/quality: the score must lie in the band
    its deviations set. A failed criterion may be sent alone. Returns accept, failed, the
    attempts used and, once the limit is reached, stop with best_seed (highest geometric mean):
    draw best_seed again to restore it from the cache."""
    return quality.check(project, target, seed, scores)


@tool()
def get_status(project: str) -> dict:
    """Every item with its state (missing, stale, unscored, rejected, blocked, ok) and the project spend.
    Stale means its inputs changed since it was drawn (prompt, sketch, key art or an element image)."""
    return quality.status(project)


@tool()
def get_history(project: str, target: str) -> dict:
    """The draws of a target: seed, kind, time, input hash, the prompt it was drawn from, scores, cost,
    and whether it was accepted. Roll back by drawing an earlier seed again with the same prompt."""
    return quality.history(project, target)


def serve() -> None:
    """Run the MCP server on stdio."""
    mcp.run()
