"""The DejaDrew MCP server (stdio).

The agent writes every prompt, looks at every image and scores it. The
server keeps the project files, builds each image request
deterministically, makes the image and background removal calls (its only AI calls), normalizes,
caches, applies the quality gate, and tracks status, history and spend.
"""

from __future__ import annotations

import functools
import sqlite3
from pathlib import Path
from typing import Literal

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from . import __version__, draw as drawing, guides, prompts, quality, request
from . import project as projects
from . import style as styles
from .imagegen import ImageGenError

mcp = MCPServer(
    "dejadrew",
    version=__version__,
    instructions=(
        "DejaDrew draws consistent image assets (storyboards, key art, character sheets, "
        "backgrounds, sprites) in one style. Before any other DejaDrew tool, call "
        "get_guide('project'). Call get_guide('prompting') before writing prompts and "
        "get_guide('quality') before scoring images; call them again when their text is no "
        "longer in the conversation. Pass absolute paths."
    ),
)


def _guide(name: str):
    """A resource reader for rules/<name>.md."""
    def read() -> str:
        return guides.read(name)

    return read


for _name, _description in guides.GUIDES.items():
    mcp.resource(f"dejadrew://guide/{_name}", name=f"guide-{_name}", description=_description,
                 mime_type="text/markdown")(_guide(_name))


def tool(title: str, kind: str, structured: bool | None = None, description: str | None = None):
    """Register a tool; expected failures become tool errors the agent can read.

    `kind` tells the client what a call can do: `read` changes nothing, `write` can replace
    files on disk, `draw` may call the image model, which costs money.
    """
    annotations = ToolAnnotations(
        title=title,
        read_only_hint=kind == "read",
        destructive_hint=kind == "write",
        idempotent_hint=kind != "draw",
        open_world_hint=kind == "draw",
    )

    def wrap(fn):
        @functools.wraps(fn)
        def run(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except (ValueError, OSError, ImageGenError, sqlite3.Error) as exc:
                raise ToolError(str(exc)) from exc

        return mcp.tool(title=title, description=description, annotations=annotations,
                        structured_output=structured)(run)

    return wrap


def _drawn(result: dict, png: bytes | None) -> list:
    """Tool content for a draw: the JSON result, then the image when there is one."""
    return [result] if png is None else [result, Image(data=png, format="png")]


def _written(root: Path, it: projects.Item, path: Path) -> dict:
    """The result of writing a prompt: where it is, and what looks wrong in it."""
    found = prompts.warnings(root, it)
    result = {"status": "ok", "target": it.target, "path": str(path), "warnings": found}
    if found:
        result["next"] = ("Fix the prompt now, by the rules in get_guide('prompting'), or ignore a warning that "
                          "does not apply here.")
    return result


# --- guides ------------------------------------------------------------------

@tool("Read a guide", "read", structured=False)
def get_guide(name: Literal["project", "prompting", "quality", "style-creation", "reference"]) -> str:
    """Return one of the guides to working with DejaDrew. project: how a project works, read before any
    other tool. prompting: before writing prompts. quality: the rubric, before scoring images.
    style-creation: to make a style. reference: folder layout, status, rollback, common tasks."""
    return guides.read(name)


# --- style -------------------------------------------------------------------

@tool("List ready-made styles", "read")
def list_styles() -> dict:
    """The ready-made styles that come with DejaDrew. create_project and get_style take them by name."""
    return {"styles": [
        {"name": name, "size": f"{s.width}x{s.height}", "monochrome": s.monochrome, "bg_removal": s.bg_removal,
         "look": s.prompt.split("\n\n", 1)[0], "reference": str(s.reference)}
        for name, s in ((name, styles.load(path)) for name, path in styles.bundled().items())]}


@tool("Read a style", "read")
def get_style(style_path: str) -> dict:
    """Return the parsed, validated style folder (prompt, config, reference),
    and `monochrome`: whether reference.png has no colour, so prompts should name none.
    Takes an absolute path (a project's copy too: <project>/style) or a name from list_styles. See get_guide('style-creation')."""
    return styles.load(styles.find(style_path)).describe()


@tool("Create a style", "write")
def create_style(
    path: str,
    prompt: str,
    width: int,
    height: int,
    model: str,
    quality: str | None,
    reference_image: str,
    normalization: bool = False,
    no_text: bool = True,
    bg_removal: bool = False,
    weak_color: str = "white",
    strong_color: str = "magenta",
    quality_rules: dict | None = None,
) -> dict:
    """Write and validate a style folder at an absolute path. `prompt` is the style paragraph and names no subject.
    `width` and `height` must be a size `model` can draw, as nothing is ever resized: another one is an error that lists them.
    `quality` (low|medium|high|auto) is required for OpenAI image models, else null.
    `reference_image` is copied to reference.png, without its background when `bg_removal` is on (about $0.01). The settings
    go to config.json; a board or an item can override any of them later:
    `normalization` pulls every image toward the stroke width and tones measured from reference.png;
    `no_text` makes the request forbid text in images; `bg_removal` is for looks that need no
    background (game sprites, icons, stickers): it makes the background of every image transparent, key art and
    places included, about $0.01 more per image. Choose the size and switches first, from what the images are for; ask the user when that is unclear.
    A transparent image is never sent to a model as it is: `weak_color` (a colour name, a hex value or
    "checkboard") goes behind it as a reference, and you score it on that and on `strong_color`, a
    colour the subject must not have.
    `quality_rules` takes scene_thresholds, reference_thresholds, scene_attempts, reference_attempts;
    missing ones get defaults. Follow get_guide('style-creation')."""
    return styles.write(path, prompt, width, height, model, quality, reference_image, normalization=normalization,
                        no_text=no_text, bg_removal=bg_removal, weak_color=weak_color, strong_color=strong_color,
                        rules=quality_rules).describe()


@tool("Draw a style sample", "draw", structured=False)
def draw_style_sample(style_path: str, subject: str, seed: int) -> list:
    """Draw a test subject in the style into <style>/samples/, to try a style before using it.
    Returns the image inline. See get_guide('style-creation')."""
    return _drawn(*drawing.sample(style_path, subject, seed))


# --- project and items -------------------------------------------------------

@tool("Create a project", "write")
def create_project(path: str, style_path: str) -> dict:
    """Create a project folder at an absolute path: copies the style into <path>/style and creates the
    folders. style_path is a style folder or a name from list_styles.
    Read get_guide('project') for the hierarchy and the order of work."""
    return {"status": "ok", **projects.summary(projects.create(path, style_path))}


@tool("Write the key art prompt", "write")
def set_key_art(project: str, prompt: str, elements: list[str]) -> dict:
    """Write key_art/prompt.md and elements.json: the scene the project's key art shows and the
    elements in it (at least one, each already added). Draws nothing. Draw it once those elements are
    accepted; once it exists, scenes refuse to draw until it is drawn. See get_guide('prompting')."""
    root = projects.root(project)
    it = projects.set_key_art(root, prompt, elements)
    return _written(root, it, it.prompt_file)


@tool("Write an element", "write")
def add_element(project: str, name: str, type: str, prompt: str) -> dict:
    """Add or update an element. `name` is a slug; `type` is character or background; `prompt` is its
    appearance (no pose, action or style). Draws nothing. See get_guide('prompting')."""
    root = projects.root(project)
    it = projects.add_element(root, name, type, prompt)
    return _written(root, it, it.dir)


@tool("Create a board", "write")
def add_board(
    project: str,
    name: str,
    width: int | None = None,
    height: int | None = None,
    normalization: bool | None = None,
    no_text: bool | None = None,
    bg_removal: bool | None = None,
    weak_color: str | None = None,
    strong_color: str | None = None,
    model: str | None = None,
    quality: str | None = None,
    quality_rules: dict | None = None,
) -> dict:
    """Create a board folder (a named group of scenes). The settings, when given, override the style's
    config.json for its scenes; leave them out to use the style's. They mean what they do in create_style;
    `quality_rules` may hold only the thresholds that change."""
    folder = projects.add_board(projects.root(project), name, width=width, height=height,
                                normalization=normalization, no_text=no_text, bg_removal=bg_removal,
                                weak_color=weak_color, strong_color=strong_color,
                                model=model, quality=quality, quality_rules=quality_rules)
    return {"status": "ok", "path": str(folder)}


@tool("Write a scene", "write")
def add_scene(
    project: str,
    board: str,
    scene: str,
    prompt: str,
    elements: list[str],
    width: int | None = None,
    height: int | None = None,
    normalization: bool | None = None,
    no_text: bool | None = None,
    bg_removal: bool | None = None,
    weak_color: str | None = None,
    strong_color: str | None = None,
    model: str | None = None,
    quality: str | None = None,
    quality_rules: dict | None = None,
) -> dict:
    """Add or update a scene: its prompt (the scene only: who, doing what, where; no looks, no style)
    and the elements visible in it. The settings, when given, override
    the board's and the style's config.json, as in add_board; leave them out to use those. Draws nothing. See get_guide('prompting')."""
    root = projects.root(project)
    it = projects.add_scene(root, board, scene, prompt, elements, width=width, height=height,
                            normalization=normalization, no_text=no_text, bg_removal=bg_removal,
                            weak_color=weak_color, strong_color=strong_color,
                            model=model, quality=quality, quality_rules=quality_rules)
    return _written(root, it, it.dir)


@tool("Set a sketch", "write")
def set_sketch(project: str, target: str, image_path: str) -> dict:
    """Copy an image to <target>/sketch.png, a composition guide for that item. An empty image_path
    removes the sketch. target: key_art, elements/<name> or boards/<board>/<scene>."""
    path = projects.set_sketch(projects.root(project), target, image_path)
    return {"status": "ok", "sketch": str(path) if path else None}


@tool("Preview an image request", "read")
def preview_request(project: str, target: str, instruction: str | None = None) -> dict:
    """Return the assembled request for a target (text with each image where it is attached, images in
    order, size, model) without drawing. With `instruction`, the request an edit would send."""
    root = projects.root(project)
    style = styles.load(root / "style")
    return {"status": "ok", **request.build(root, style, projects.item(root, target), instruction).describe()}


# --- drawing -----------------------------------------------------------------

_DRAW_NOTE = (
    " Returns the image inline (one with a removed background twice, on weak_color and on strong_color; `view` "
    "explains it), its path, the seed, the attempt number, and the QC criteria to score "
    "with get_guide('quality'), then call check_quality. A refusal returns status blocked: reword "
    "the prompt (get_guide('prompting')) and draw again. The same inputs and seed come back from "
    "the cache for free. If the call times out, repeat it with the same seed: it does not pay twice."
)


@tool("Draw the key art", "draw", structured=False,
      description="Draw key_art/image.png, the style reference of every scene, with its "
      "elements' images attached." + _DRAW_NOTE)
def draw_key_art(project: str, seed: int) -> list:
    return _drawn(*drawing.draw(project, "key_art", seed))


@tool("Draw an element", "draw", structured=False,
      description="Draw the element's image.png (a character sheet or an empty background)."
      + _DRAW_NOTE)
def draw_element(project: str, name: str, seed: int) -> list:
    return _drawn(*drawing.draw(project, f"elements/{name}", seed))


@tool("Draw a scene", "draw", structured=False,
      description="Draw the scene's image.png with its elements' images attached." + _DRAW_NOTE)
def draw_scene(project: str, board: str, scene: str, seed: int) -> list:
    return _drawn(*drawing.draw(project, f"boards/{board}/{scene}", seed))


_EDIT = ("Image-to-image: change the {}'s current image.png by `instruction`, with the same references. "
         "Use it for a local fix; redraw (maybe with a reworded prompt) for a broad one.")


@tool("Edit the key art", "draw", structured=False,
      description=_EDIT.format("key art") + _DRAW_NOTE)
def edit_key_art(project: str, instruction: str, seed: int) -> list:
    return _drawn(*drawing.draw(project, "key_art", seed, instruction))


@tool("Edit an element", "draw", structured=False,
      description=_EDIT.format("element") + _DRAW_NOTE)
def edit_element(project: str, name: str, instruction: str, seed: int) -> list:
    return _drawn(*drawing.draw(project, f"elements/{name}", seed, instruction))


@tool("Edit a scene", "draw", structured=False,
      description=_EDIT.format("scene") + _DRAW_NOTE)
def edit_scene(project: str, board: str, scene: str, instruction: str, seed: int) -> list:
    return _drawn(*drawing.draw(project, f"boards/{board}/{scene}", seed, instruction))


@tool("Restore an earlier image", "write", structured=False)
def restore_image(project: str, target: str, draw: int) -> list:
    """Bring back an earlier draw or edit of a target as its image.png, for free: `draw` is the number
    check_quality returns as best_draw, or one from get_history. (With bg_removal, about $0.01 if its background was never removed.)
    Returns the image inline."""
    return _drawn(*drawing.restore(project, target, draw))


@tool("Normalize an image", "write")
def normalize(project: str, image_path: str) -> dict:
    """Post-process an image the server did not draw (imported artwork), in place, the way draws are:
    background removal, then normalization, whichever config.json turns on (that
    of the item whose folder holds the image, else the style's). Removing a background costs about $0.01. An image already
    done is left alone."""
    return drawing.normalize_file(project, image_path)


@tool("View an image for scoring", "read", structured=False)
def view_image(project: str, image_path: str) -> list:
    """Make the picture to score an image from, inline. A transparent image is shown twice, on the weak_color
    and on the strong_color of its config.json settings; any other as it is. Draws return this picture
    already: use the tool for the transparent files to compare against, and to look at an image again.
    Writes nothing and is free. Takes an absolute path."""
    return _drawn(*drawing.view(project, image_path))


# --- quality and status ------------------------------------------------------

@tool("Record scores", "write")
def check_quality(project: str, target: str, seed: int, scores: dict[str, quality.CriterionScore]) -> dict:
    """Deterministic quality gate. `scores` is {criterion: {"reasoning", "deviations", "score"}}, written
    in that order and scored with the rubric in get_guide('quality'): the score must lie in the band
    its deviations set. A failed criterion may be sent alone. Returns accept, failed, the
    attempts used and, once the limit is reached, stop with best_draw (highest geometric mean):
    call restore_image with it."""
    return quality.check(project, target, seed, scores)


@tool("Project status", "read")
def get_status(project: str) -> dict:
    """Every item with its state (missing, stale, unscored, rejected, blocked, ok) and the project spend.
    Stale means its inputs changed since it was drawn (prompt, sketch, key art or an element image)."""
    return quality.status(project)


@tool("Draw history", "read")
def get_history(project: str, target: str) -> dict:
    """The draws of a target: seed, kind, time, input hash, the prompt it was drawn from, scores, cost,
    and whether it was accepted. Roll back with restore_image and its draw number."""
    return quality.history(project, target)


def serve() -> None:
    """Run the MCP server on stdio."""
    mcp.run()
