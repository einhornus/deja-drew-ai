"""A project folder: the style copy, key art, elements and boards of scenes.

    <project>/style/                      copy of the style folder
    <project>/elements/<name>/meta.json   {"type": "character" | "background"}
    <project>/elements/<name>/prompt.md
    <project>/key_art/prompt.md, elements.json
                                          optional; drawn after its elements,
                                          before any scene
    <project>/boards/<board>/<scene>/prompt.md, elements.json
    every item folder: sketch.png? image.png?
    every item and board folder: config.json?  overrides of the style's settings for the images below it

A target is the path of a drawable item relative to the project:
`key_art`, `elements/<name>` or `boards/<board>/<scene>`.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from . import sizes
from . import style as styles
from .config import STATE_DIR

SLUG = re.compile(r"^[a-z0-9_-]+$")
ELEMENT_TYPES = ("character", "background")


@dataclass(frozen=True)
class Item:
    """One drawable item of a project: the key art, an element or a scene."""

    target: str
    kind: str  # key_art, character, background or scene
    dir: Path

    @property
    def image(self) -> Path:
        return self.dir / "image.png"

    @property
    def sketch(self) -> Path:
        return self.dir / "sketch.png"

    @property
    def prompt_file(self) -> Path:
        return self.dir / "prompt.md"

    def prompt(self) -> str:
        """The item's prompt.md, stripped. Raises ValueError when it is missing or empty."""
        text = self.prompt_file.read_text(encoding="utf-8").strip() if self.prompt_file.is_file() else ""
        if not text:
            raise ValueError(f"{self.target} has no prompt.md")
        return text

    def elements(self) -> list[str]:
        """Element names in the elements.json of a scene or of the key art."""
        if self.kind not in ("scene", "key_art"):
            return []
        return read_json(self.dir / "elements.json", [])


def root(project: str | Path) -> Path:
    """The resolved project folder. Raises when it has no `style` folder."""
    path = Path(project).expanduser().resolve()
    if not (path / "style").is_dir():
        raise FileNotFoundError(f"{path} is not a project (no style folder). Pass the absolute path of a project, "
                                "or run create_project first.")
    return path


def slug(value: str, what: str) -> str:
    """Return `value` if it is a valid slug, else raise ValueError naming `what`."""
    if not isinstance(value, str) or not SLUG.match(value):
        raise ValueError(f"{what} {value!r} must be a slug: lowercase letters, digits, _ and - only")
    return value


def display(name: str) -> str:
    """How an element is named in a request: `fox_winter` -> `Fox winter`."""
    text = name.replace("_", " ").replace("-", " ").strip()
    return text[:1].upper() + text[1:]


def item(project_root: Path, target: str) -> Item:
    """Resolve a target (`key_art`, `elements/<name>`, `boards/<board>/<scene>`) to its Item."""
    parts = target.strip().strip("/").split("/")
    if parts == ["key_art"]:
        return Item("key_art", "key_art", project_root / "key_art")
    if len(parts) == 2 and parts[0] == "elements":
        folder = project_root / "elements" / slug(parts[1], "element")
        meta = folder / "meta.json"
        if not meta.is_file():
            raise ValueError(f"No element {parts[1]!r}. Add it with add_element.")
        kind = read_json(meta, {}).get("type")
        if kind not in ELEMENT_TYPES:
            raise ValueError(f"{meta} type must be character or background")
        return Item(f"elements/{parts[1]}", kind, folder)
    if len(parts) == 3 and parts[0] == "boards":
        board, scene = slug(parts[1], "board"), slug(parts[2], "scene")
        folder = project_root / "boards" / board / scene
        if not (folder / "prompt.md").is_file():
            raise ValueError(f"No scene {scene!r} in board {board!r}. Add it with add_scene.")
        return Item(f"boards/{board}/{scene}", "scene", folder)
    raise ValueError(f"Bad target {target!r}: use key_art, elements/<name> or boards/<board>/<scene>")


def items(project_root: Path) -> list[Item]:
    """Every item, in the order of work: elements, key art, scenes."""
    out: list[Item] = []
    for folder in sorted((project_root / "elements").glob("*/meta.json")):
        out.append(item(project_root, f"elements/{folder.parent.name}"))
    if (project_root / "key_art" / "prompt.md").is_file():
        out.append(item(project_root, "key_art"))
    for folder in sorted((project_root / "boards").glob("*/*/prompt.md")):
        out.append(item(project_root, f"boards/{folder.parent.parent.name}/{folder.parent.name}"))
    return out


def styled(project_root: Path, style: styles.Style, folder: Path) -> styles.Style:
    """`style` with the settings that apply to an image in `folder`.

    Each setting comes from the deepest config.json that has it: the item's own, then its
    board's (for a scene), then the style's.
    """
    return style.override(_overrides(project_root, folder))


def _overrides(project_root: Path, folder: Path) -> dict:
    """The settings the config.json files between the project and `folder` override, the deepest one winning."""
    try:
        parts = folder.relative_to(project_root).parts
    except ValueError:  # outside the project
        return {}
    if not parts or parts[0] not in ("key_art", "elements", "boards"):
        return {}
    top = 1 if parts[0] == "key_art" else 2  # `elements` and `boards` only hold folders
    found = {}
    for depth in range(top, len(parts) + 1):
        found = styles.merge(found, styles.read_config(project_root.joinpath(*parts[:depth])))
    return found


def summary(project_root: Path) -> dict:
    """What the project holds: key art present, element names, boards, scene targets."""
    found = items(project_root)
    return {
        "project": str(project_root),
        "style": str(project_root / "style"),
        "key_art": any(i.kind == "key_art" for i in found),
        "elements": [i.target.split("/")[1] for i in found if i.kind in ELEMENT_TYPES],
        "boards": sorted(p.name for p in (project_root / "boards").iterdir() if p.is_dir()),
        "scenes": [i.target for i in found if i.kind == "scene"],
    }


# --- writers -----------------------------------------------------------------

def create(path: str | Path, style_path: str | Path) -> Path:
    """Create a project folder from a style, a folder or a ready-made name (copied into `<path>/style`)."""
    project_root = Path(path).expanduser().resolve()
    if (project_root / "style").exists():
        raise ValueError(f"{project_root} already has a style folder")
    source = styles.load(styles.find(style_path))  # validate before copying
    project_root.mkdir(parents=True, exist_ok=True)
    styles.copy(source.path, project_root / "style")
    for name in ("elements", "boards", STATE_DIR):
        (project_root / name).mkdir(exist_ok=True)
    return project_root


def set_key_art(project_root: Path, prompt: str, elements: list[str]) -> Item:
    """Write key_art/prompt.md and elements.json.

    The key art shows the project's elements, so it lists at least one, and
    every listed element must already exist.
    """
    names = _element_names(project_root, elements)
    if not names:
        raise ValueError("The key art shows the project's elements: list at least one.")
    folder = project_root / "key_art"
    _write_prompt(folder, prompt)
    write_json(folder / "elements.json", names)
    return item(project_root, "key_art")


def add_element(project_root: Path, name: str, kind: str, prompt: str) -> Item:
    """Write an element's prompt.md and meta.json, creating or updating it."""
    if kind not in ELEMENT_TYPES:
        raise ValueError("type must be character or background")
    folder = project_root / "elements" / slug(name, "element")
    _write_prompt(folder, prompt)
    write_json(folder / "meta.json", {"type": kind})
    return item(project_root, f"elements/{name}")


def add_board(project_root: Path, name: str, **config) -> Path:
    """Create a board folder. `config` holds overrides for its config.json; None leaves a setting alone."""
    folder = project_root / "boards" / slug(name, "board")
    config = _checked(project_root, folder, config)
    folder.mkdir(parents=True, exist_ok=True)
    styles.write_config(folder, config)
    return folder


def add_scene(
    project_root: Path,
    board: str,
    scene: str,
    prompt: str,
    elements: list[str],
    **config,
) -> Item:
    """Write a scene's prompt.md and elements.json, and the overrides in `config` to its config.json.

    The board and every listed element must already exist.
    """
    board_dir = project_root / "boards" / slug(board, "board")
    if not board_dir.is_dir():
        raise ValueError(f"No board {board!r}. Add it with add_board.")
    names = _element_names(project_root, elements)
    folder = board_dir / slug(scene, "scene")
    config = _checked(project_root, folder, config)
    _write_prompt(folder, prompt)
    write_json(folder / "elements.json", names)
    styles.write_config(folder, config)
    return item(project_root, f"boards/{board}/{scene}")


def set_sketch(project_root: Path, target: str, image_path: str) -> Path | None:
    """Copy `image_path` to the target's sketch.png as PNG; an empty path removes it."""
    it = item(project_root, target)
    if not image_path:
        it.sketch.unlink(missing_ok=True)
        return None
    source = Path(image_path).expanduser()
    if not source.is_file():
        raise FileNotFoundError(f"No image at {source}")
    it.dir.mkdir(parents=True, exist_ok=True)
    with Image.open(source) as img:
        img.save(it.sketch, "PNG")
    return it.sketch


def read_tags(path: Path) -> dict[str, str]:
    """PNG text chunks written by the server: input_hash, seed, normalized, bg_removed."""
    try:
        with Image.open(path) as img:
            return {k: img.info[k] for k in ("input_hash", "seed", "normalized", "bg_removed")
                    if isinstance(img.info.get(k), str)}
    except OSError:
        return {}


def read_json(path: Path, default):
    """Parse a JSON file, or return `default` when it does not exist."""
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} is not valid JSON: {exc}") from exc


def write_json(path: Path, data) -> None:
    """Write `data` as indented UTF-8 JSON, creating parent folders."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _element_names(project_root: Path, elements: list[str]) -> list[str]:
    """Validate an elements list: slugs of existing elements, each once."""
    names = [slug(n, "element") for n in elements]
    unknown = [n for n in names if not (project_root / "elements" / n / "meta.json").is_file()]
    if unknown:
        raise ValueError(f"Unknown elements: {', '.join(unknown)}. Add them with add_element first.")
    if len(set(names)) != len(names):
        raise ValueError("elements lists a name twice")
    return names


def _write_prompt(folder: Path, prompt: str) -> None:
    if not prompt or not prompt.strip():
        raise ValueError("prompt is empty")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "prompt.md").write_text(prompt.strip() + "\n", encoding="utf-8")


def _checked(project_root: Path, folder: Path, config: dict) -> dict:
    """The overrides in `config` that are not None, checked with the settings `folder` has already.

    `quality_rules` is taken apart into its settings. Refuses half a size, and a size and
    model that do not go together.
    """
    config = {key: value for key, value in config.items() if value is not None}
    config.update(styles.quality_rules(config.pop("quality_rules", None)))
    if ("width" in config) != ("height" in config):
        raise ValueError("give both width and height, as positive integers")
    if not config:
        return config
    config = styles.check_config(config, folder / "config.json")
    found = styles.load(project_root / "style").override(styles.merge(_overrides(project_root, folder), config))
    if {"model", "width"} & set(config):
        sizes.native(found.model, found.width, found.height)
    return config
