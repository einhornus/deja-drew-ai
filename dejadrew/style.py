"""A style folder: the look shared by every image of a project.

    prompt.md           style paragraph sent with every request; names no subject
    config.json         every setting, in one flat object:
                        "model", "quality", "max_reference_images", "reference_order",
                        "width", "height", "normalization", "no_text", "bg_removal",
                        "weak_color", "strong_color",
                        "scene_thresholds": {style, elements, technical, scene},
                        "reference_thresholds": {style, elements, description, technical, scene},
                        "scene_attempts", "reference_attempts";
                        a board or an item can override any of them (`project.styled`)
    reference.png       the style in general

`load` parses and validates the folder strictly. `write` creates one,
filling defaults for whatever is not given. With `bg_removal` it also removes the
background of the reference, so the reference looks like the images drawn from it.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, replace
from functools import cached_property
from pathlib import Path

from PIL import Image

from . import backdrop, background, sizes
from .config import STYLES_DIR
from .imagegen import decode, is_openai
from .normalize import is_cut_out, is_monochrome
from .store import Store

QUALITIES = ("auto", "low", "medium", "high")
GROUPS = ("style", "background", "character", "sketch")
# Reference items are the images other images are drawn from: the elements
# (characters and backgrounds) and the key art. Every scene depends on them,
# so they take the stricter reference thresholds and the larger attempt limit.
REFERENCE_KINDS = ("character", "background", "key_art")
# The criteria each threshold set of config.json names, in scoring order.
# Elements use style, description and technical of the reference set; the key
# art uses style, elements, technical and scene.
THRESHOLD_SETS = {
    "scene_thresholds": ("style", "elements", "technical", "scene"),
    "reference_thresholds": ("style", "elements", "description", "technical", "scene"),
}
ATTEMPT_KEYS = ("scene_attempts", "reference_attempts")
# Keys of earlier versions, and what replaced them.
_RENAMED = {
    "element_thresholds": "reference_thresholds",
    "attempts": "scene_attempts",
    "element_attempts": "reference_attempts",
}

SWITCHES = ("normalization", "no_text", "bg_removal")
# What `write` fills in for whatever is not given.
DEFAULTS = {
    "model": "google/gemini-nano-banana-2.1",
    "quality": None,
    "max_reference_images": 8,
    "reference_order": list(GROUPS),
    "normalization": False,
    "no_text": True,
    "bg_removal": False,
    "weak_color": "white",
    "strong_color": "magenta",
    "scene_thresholds": {"style": 80, "elements": 80, "technical": 70, "scene": 80},
    "reference_thresholds": {"style": 80, "elements": 89, "description": 89, "technical": 70, "scene": 89},
    "scene_attempts": 5,
    "reference_attempts": 15,
}
# Every key of config.json, in the order it is written. Each is a field of `Style`.
CONFIG_KEYS = ("model", "quality", "max_reference_images", "reference_order", "width", "height", *SWITCHES,
               "weak_color", "strong_color", *THRESHOLD_SETS, *ATTEMPT_KEYS)
REQUIRED = ("model", "width", "height", *THRESHOLD_SETS)  # in the config of a style
# Up to 0.3.5 the settings were in several files. The keys to take from each, under their names there;
# None for a file whose keys are all settings.
_OLD_FILES = {
    "size.json": {"width": "width", "height": "height"},
    "normalization.json": {"normalization": "enabled", "no_text": "no_text", "bg_removal": "transparent"},
    "model.json": {key: key for key in ("model", "quality", "max_reference_images", "reference_order")},
    "output.json": None,
    "quality.json": None,
}


@dataclass(frozen=True)
class Style:
    """A parsed and validated style folder. Its settings are the keys of config.json."""

    path: Path
    prompt: str
    model: str
    quality: str | None
    max_reference_images: int
    reference_order: list[str]
    width: int
    height: int
    normalization: bool  # images are pulled toward the look measured from reference.png
    no_text: bool  # the request forbids text in the image (request.RULES)
    bg_removal: bool  # the background is made transparent (background.remove)
    weak_color: str  # behind transparent references, and in the first panel of the scoring picture
    strong_color: str  # in its second panel
    scene_thresholds: dict[str, int | None]  # scenes
    reference_thresholds: dict[str, int | None]  # elements and key art
    scene_attempts: int
    reference_attempts: int

    def __post_init__(self) -> None:
        _check_together(self.model, self.quality, self.weak_color, self.strong_color)

    @property
    def reference(self) -> Path:
        return self.path / "reference.png"

    @cached_property
    def monochrome(self) -> bool:
        """Whether reference.png has no colour. Read from the image, never stored."""
        return is_monochrome(self.reference)

    def thresholds(self, kind: str) -> dict[str, int | None]:
        """The threshold set for an item kind: reference items, else scenes."""
        return self.reference_thresholds if kind in REFERENCE_KINDS else self.scene_thresholds

    def attempt_limit(self, kind: str) -> int:
        """The attempt limit of a QC round for an item kind."""
        return self.reference_attempts if kind in REFERENCE_KINDS else self.scene_attempts

    def describe(self) -> dict:
        """The parsed style, as JSON, for `get_style`."""
        return {
            "path": str(self.path),
            "prompt": self.prompt,
            "config": {key: getattr(self, key) for key in CONFIG_KEYS},
            "monochrome": self.monochrome,
            "reference": str(self.reference),
        }

    def override(self, given: dict) -> Style:
        """This style with the settings of `given`, as `merge` applies them. Raises ValueError when they do not fit."""
        return replace(self, **merge({key: getattr(self, key) for key in CONFIG_KEYS}, given))


def merge(base: dict, given: dict) -> dict:
    """The settings of `base`, overridden by those of `given`. Threshold sets are merged criterion by criterion."""
    out = {**base, **given}
    for key in THRESHOLD_SETS:
        if key in base and key in given:
            out[key] = {**base[key], **given[key]}
    return out


def check_config(data, where: str | Path) -> dict:
    """Validate settings, all of them or only some, and return them. `where` names the file in errors."""
    if not isinstance(data, dict):
        raise ValueError(f"{where} must be a JSON object")
    old = [k for k in _RENAMED if k in data]
    if old:
        raise ValueError(f"{where} uses old keys: rename "
                         + ", ".join(f"{k} to {_RENAMED[k]}" for k in old)
                         + " (reference_thresholds also take elements and scene, for the key art)")
    unknown = sorted(set(data) - set(CONFIG_KEYS))
    if unknown:
        raise ValueError(f"{where} has unknown keys: {', '.join(unknown)} (it takes {', '.join(CONFIG_KEYS)})")
    return {key: _setting(key, value, where) for key, value in data.items()}


def _setting(key: str, value, where: str | Path):
    """One validated setting, tidied."""
    if key == "model":
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{where} model must be the name of an image model")
        return value.strip()
    if key == "quality":
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        if not isinstance(value, str) or value.strip().lower() not in QUALITIES:
            raise ValueError(f"{where} quality must be null or one of: {', '.join(QUALITIES)}")
        return value.strip().lower()
    if key == "reference_order":
        if not isinstance(value, (list, tuple)) or sorted(map(str, value)) != sorted(GROUPS):
            raise ValueError(f"{where} reference_order must list each of {', '.join(GROUPS)} once")
        return list(value)
    if key in ("weak_color", "strong_color"):
        if key == "weak_color" and value == backdrop.CHECKBOARD:
            return value
        try:
            backdrop.rgb(value)
        except ValueError as exc:
            other = f", or {backdrop.CHECKBOARD}" if key == "weak_color" else ""
            raise ValueError(f"{where} {key}: {exc}{other}") from exc
        return value
    if key in SWITCHES:
        if not isinstance(value, bool):
            raise ValueError(f"{where} {key} must be true or false")
        return value
    if key in THRESHOLD_SETS:
        allowed = THRESHOLD_SETS[key]
        if not isinstance(value, dict):
            raise ValueError(f"{where} {key} must be an object of thresholds for {', '.join(allowed)}")
        extra = sorted(set(value) - set(allowed))
        if extra:
            raise ValueError(f"{where} {key} has unknown keys: {', '.join(extra)}")
        for name, bar in value.items():
            if bar is not None and (isinstance(bar, bool) or not isinstance(bar, int) or not 0 <= bar <= 100):
                raise ValueError(f"{where} {key}.{name} must be an integer from 0 to 100, or null")
        return dict(value)
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{where} {key} must be a positive integer")
    return value


def _check_together(model: str, quality: str | None, weak_color: str, strong_color: str) -> None:
    """Refuse settings that are valid one by one but not together."""
    if quality is None and is_openai(model):
        raise ValueError(f"config.json needs quality ({', '.join(QUALITIES)}) for {model}, an OpenAI image model")
    if backdrop.key(weak_color) == backdrop.key(strong_color):
        raise ValueError(f"weak_color and strong_color are both {strong_color}: config.json needs two that differ")


def quality_rules(given: dict | None) -> dict:
    """The `quality_rules` of a tool call as settings: thresholds and attempts only, without those that are None."""
    given = {key: value for key, value in (given or {}).items() if value is not None}
    allowed = (*THRESHOLD_SETS, *ATTEMPT_KEYS)
    unknown = sorted(set(given) - set(allowed) - set(_RENAMED))
    if unknown:
        raise ValueError(f"quality_rules has unknown keys: {', '.join(unknown)} (it takes {', '.join(allowed)})")
    return check_config(given, "quality_rules")


def read_config(folder: Path) -> dict:
    """The settings the config.json of `folder` has; empty when there is none.

    Settings it lacks are taken from the files of earlier versions, if they are still there.
    """
    found = {}
    for name, keys in _OLD_FILES.items():
        where = folder / name
        if where.is_file():
            raw = _read(where)
            if keys is not None:
                raw = {key: raw[old] for key, old in keys.items() if old in raw}
            found = merge(found, check_config(raw, where))
    where = folder / "config.json"
    return merge(found, check_config(_read(where), where)) if where.is_file() else found


def write_config(folder: Path, given: dict) -> None:
    """Set the settings of `given` in the config.json of `folder`, keeping its others."""
    if not given:
        return
    _write_config(folder, merge(read_config(folder), check_config(given, folder / "config.json")))


def _write_config(folder: Path, config: dict) -> None:
    text = json.dumps({key: config[key] for key in CONFIG_KEYS if key in config}, indent=2, ensure_ascii=False)
    (folder / "config.json").write_text(text + "\n", encoding="utf-8")
    for name in _OLD_FILES:  # their settings are in config.json now
        (folder / name).unlink(missing_ok=True)


def bundled() -> dict[str, Path]:
    """The ready-made styles that come with the package, by name."""
    return {p.name: p for p in sorted(STYLES_DIR.iterdir()) if (p / "prompt.md").is_file()}


def find(name_or_path: str | Path) -> Path:
    """A style folder from its path or a ready-made style's name. An existing folder wins."""
    folder = Path(name_or_path).expanduser().resolve()
    if folder.is_dir():
        return folder
    ready = bundled()
    if str(name_or_path) in ready:
        return ready[str(name_or_path)]
    raise FileNotFoundError(f"No style folder at {folder}, and no ready-made style has that name "
                            f"({', '.join(ready)}). Pass an absolute path or one of those names.")


def load(path: str | Path) -> Style:
    """Parse and validate the style folder at `path`. Raises ValueError on any problem."""
    folder = Path(path).expanduser().resolve()
    if not folder.is_dir():
        raise FileNotFoundError(f"No style folder at {folder}")
    prompt_file = folder / "prompt.md"
    prompt = prompt_file.read_text(encoding="utf-8").strip() if prompt_file.is_file() else ""
    if not prompt:
        raise ValueError(f"{prompt_file} is missing or empty")
    if not (folder / "reference.png").is_file():
        raise ValueError(f"{folder / 'reference.png'} is missing")

    config = read_config(folder)
    missing = [key for key in REQUIRED if key not in config]
    if missing:
        raise ValueError(f"{folder / 'config.json'} needs {', '.join(missing)}")
    config = {**DEFAULTS, **config}
    for key, names in THRESHOLD_SETS.items():  # a criterion the style leaves out is not scored
        config[key] = {name: config[key].get(name) for name in names}
    return Style(path=folder, prompt=prompt, **config)


def write(
    path: str | Path,
    prompt: str,
    width: int,
    height: int,
    model: str,
    quality: str | None,
    reference_image: str | Path,
    normalization: bool = DEFAULTS["normalization"],
    no_text: bool = DEFAULTS["no_text"],
    bg_removal: bool = DEFAULTS["bg_removal"],
    weak_color: str = DEFAULTS["weak_color"],
    strong_color: str = DEFAULTS["strong_color"],
    rules: dict | None = None,
) -> Style:
    """Write a style folder (replacing its files) and return it validated. `rules` are its `quality_rules`.

    Raises ValueError, before anything is written, when a setting is wrong or `model` cannot draw `width`x`height`.

    With `bg_removal`, reference.png is `reference_image` without its background: a paid call,
    unless that image is a cut-out already or was cut out for this style before. It comes
    first, so nothing is replaced when it fails.
    """
    folder = Path(path).expanduser().resolve()
    source = Path(reference_image).expanduser()
    if not source.is_file():
        raise FileNotFoundError(f"No reference image at {source}")
    config = merge(DEFAULTS, check_config({
        "model": model, "quality": quality, "width": width, "height": height, "normalization": normalization,
        "no_text": no_text, "bg_removal": bg_removal, "weak_color": weak_color, "strong_color": strong_color,
        **quality_rules(rules)}, "create_style"))
    sizes.native(config["model"], width, height)
    _check_together(config["model"], config["quality"], weak_color, strong_color)
    if bg_removal:
        background.check_size(width, height)
    cut = _cut_out(source, folder) if bg_removal else None
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "prompt.md").write_text(prompt.strip() + "\n", encoding="utf-8")
    _write_config(folder, config)
    target = folder / "reference.png"
    if cut is not None:
        cut.save(target, "PNG")
    elif source.resolve() != target:
        with Image.open(source) as img:
            img.save(target, "PNG")
    return load(folder)


def _cut_out(source: Path, folder: Path) -> Image.Image | None:
    """The image at `source` without its background, or None when it is a cut-out already."""
    with Image.open(source) as img:
        if is_cut_out(img):
            return None
    img = decode(source.read_bytes())
    with Store(folder) as db:
        return background.remove(img, db)[0]


def copy(source: Path, destination: Path) -> None:
    """Copy a style folder, leaving out its candidate references, its samples and its database."""
    shutil.copytree(source, destination, ignore=shutil.ignore_patterns("references", "samples", ".dejadrew"))


# --- parsing helpers ---------------------------------------------------------

def _read(path: Path) -> dict:
    if not path.is_file():
        raise ValueError(f"{path} is missing")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{path} must be a JSON object")
    return data
