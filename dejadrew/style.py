"""A style folder: the look shared by every image of a project.

    prompt.md           style paragraph sent with every request; names no subject
    model.json          {"model", "quality", "max_reference_images", "reference_order"}
    output.json         {"width", "height", "normalization", "no_text", "bg_removal",
                         "weak_color", "strong_color"};
                        a board or an item can override any of them (`project.styled`)
    quality.json        {"scene_thresholds": {style, elements, technical, scene},
                         "reference_thresholds": {style, elements, description,
                                                  technical, scene},
                         "scene_attempts", "reference_attempts"}
    reference.png       the style in general

`load` parses and validates the folder strictly. `write` creates one,
filling defaults for whatever is not given. With `bg_removal` it also removes the
background of the reference, so the reference looks like the images drawn from it.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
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
# The criteria each threshold set of quality.json names, in scoring order.
# Elements use style, description and technical of the reference set; the key
# art uses style, elements, technical and scene.
THRESHOLD_SETS = {
    "scene_thresholds": ("style", "elements", "technical", "scene"),
    "reference_thresholds": ("style", "elements", "description", "technical", "scene"),
}
ATTEMPT_KEYS = ("scene_attempts", "reference_attempts")
# quality.json keys of earlier versions, and what replaced them.
_RENAMED = {
    "element_thresholds": "reference_thresholds",
    "attempts": "scene_attempts",
    "element_attempts": "reference_attempts",
}

DEFAULT_MODEL = {
    "model": "google/gemini-nano-banana-2.1",
    "quality": None,
    "max_reference_images": 8,
    "reference_order": list(GROUPS),
}
SWITCHES = ("normalization", "no_text", "bg_removal")
DEFAULT_OUTPUT = {"normalization": False, "no_text": True, "bg_removal": False,
                  "weak_color": "white", "strong_color": "magenta"}
OUTPUT_KEYS = ("width", "height", *DEFAULT_OUTPUT)
# Up to 0.3.4 these settings were in two files, under these names.
_OLD_OUTPUT = {
    "size.json": {"width": "width", "height": "height"},
    "normalization.json": {"normalization": "enabled", "no_text": "no_text", "bg_removal": "transparent"},
}
DEFAULT_QUALITY = {
    "scene_thresholds": {"style": 80, "elements": 80, "technical": 70, "scene": 80},
    "reference_thresholds": {"style": 80, "elements": 89, "description": 89, "technical": 70, "scene": 89},
    "scene_attempts": 5,
    "reference_attempts": 15,
}


@dataclass(frozen=True)
class Style:
    """A parsed and validated style folder."""

    path: Path
    prompt: str
    model: str
    quality: str | None
    max_reference_images: int
    reference_order: tuple[str, ...]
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
        if backdrop.key(self.weak_color) == backdrop.key(self.strong_color):
            raise ValueError(f"weak_color and strong_color are both {self.strong_color}: output.json needs two that differ")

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
        """The parsed files, as JSON, for `get_style`."""
        return {
            "path": str(self.path),
            "prompt": self.prompt,
            "model": _read(self.path / "model.json"),
            "output": {key: getattr(self, key) for key in OUTPUT_KEYS},
            "monochrome": self.monochrome,
            "quality": _read(self.path / "quality.json"),
            "reference": str(self.reference),
        }


def check_output(data, where: str | Path) -> dict:
    """Validate output settings, all of them or only some. `where` names the file in errors."""
    if not isinstance(data, dict):
        raise ValueError(f"{where} must be a JSON object")
    unknown = sorted(set(data) - set(OUTPUT_KEYS))
    if unknown:
        raise ValueError(f"{where} has unknown keys: {', '.join(unknown)} (it takes {', '.join(OUTPUT_KEYS)})")
    for key, value in data.items():
        if key in ("weak_color", "strong_color"):
            if key == "weak_color" and value == backdrop.CHECKBOARD:
                continue
            try:
                backdrop.rgb(value)
            except ValueError as exc:
                other = f", or {backdrop.CHECKBOARD}" if key == "weak_color" else ""
                raise ValueError(f"{where} {key}: {exc}{other}") from exc
        elif key in SWITCHES:
            if not isinstance(value, bool):
                raise ValueError(f"{where} {key} must be true or false")
        elif isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError(f"{where} {key} must be a positive integer")
    return data


def read_output(folder: Path) -> dict:
    """The settings the output.json of `folder` has; empty when there is none.

    Settings it lacks are taken from the files of earlier versions, if they are still
    there; whatever else those hold is ignored.
    """
    found = {}
    for name, keys in _OLD_OUTPUT.items():
        if (folder / name).is_file():
            raw = _read(folder / name)
            found.update(check_output({key: raw[old] for key, old in keys.items() if old in raw}, folder / name))
    where = folder / "output.json"
    if where.is_file():
        found.update(check_output(_read(where), where))
    return found


def write_output(folder: Path, given: dict) -> None:
    """Set the settings of `given` that are not None in the output.json of `folder`, keeping its others."""
    given = {key: value for key, value in given.items() if value is not None}
    if not given:
        return
    where = folder / "output.json"
    merged = {**read_output(folder), **check_output(given, where)}
    _write(where, {key: merged[key] for key in OUTPUT_KEYS if key in merged})
    for name in _OLD_OUTPUT:  # their settings are in output.json now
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

    m = _read(folder / "model.json")
    model = m.get("model")
    if not isinstance(model, str) or not model.strip():
        raise ValueError(f"{folder / 'model.json'} needs a model")
    model = model.strip()
    quality = _quality(folder / "model.json", m.get("quality"), model)
    cap = m.get("max_reference_images", DEFAULT_MODEL["max_reference_images"])
    if not isinstance(cap, int) or isinstance(cap, bool) or cap < 1:
        raise ValueError(f"{folder / 'model.json'} max_reference_images must be a positive integer")
    order = m.get("reference_order", DEFAULT_MODEL["reference_order"])
    if not isinstance(order, list) or sorted(order) != sorted(GROUPS):
        raise ValueError(f"{folder / 'model.json'} reference_order must list each of {', '.join(GROUPS)} once")

    output = {**DEFAULT_OUTPUT, **read_output(folder)}
    if "width" not in output or "height" not in output:
        raise ValueError(f"{folder / 'output.json'} needs width and height")
    scene_thresholds, reference_thresholds, scene_attempts, reference_attempts = _quality_rules(folder / "quality.json")
    return Style(
        path=folder,
        prompt=prompt,
        model=model,
        quality=quality,
        max_reference_images=cap,
        reference_order=tuple(order),
        **output,
        scene_thresholds=scene_thresholds,
        reference_thresholds=reference_thresholds,
        scene_attempts=scene_attempts,
        reference_attempts=reference_attempts,
    )


def write(
    path: str | Path,
    prompt: str,
    width: int,
    height: int,
    model: str,
    quality: str | None,
    reference_image: str | Path,
    normalization: bool = DEFAULT_OUTPUT["normalization"],
    no_text: bool = DEFAULT_OUTPUT["no_text"],
    bg_removal: bool = DEFAULT_OUTPUT["bg_removal"],
    weak_color: str = DEFAULT_OUTPUT["weak_color"],
    strong_color: str = DEFAULT_OUTPUT["strong_color"],
    quality_rules: dict | None = None,
) -> Style:
    """Write a style folder (replacing its files) and return it validated.

    Raises ValueError, before anything is written, when `model` cannot draw `width`x`height`.

    With `bg_removal`, reference.png is `reference_image` without its background: a paid call,
    unless that image is a cut-out already or was cut out for this style before. It comes
    first, so nothing is replaced when it fails.
    """
    folder = Path(path).expanduser().resolve()
    source = Path(reference_image).expanduser()
    if not source.is_file():
        raise FileNotFoundError(f"No reference image at {source}")
    model = model.strip()
    sizes.native(model, width, height)
    if bg_removal:
        background.check_size(width, height)
    cut = _cut_out(source, folder) if bg_removal else None
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "prompt.md").write_text(prompt.strip() + "\n", encoding="utf-8")
    _write(folder / "model.json", {**DEFAULT_MODEL, "model": model, "quality": quality})
    _write(folder / "output.json", {"width": width, "height": height, "normalization": normalization,
                                    "no_text": no_text, "bg_removal": bg_removal,
                                    "weak_color": weak_color, "strong_color": strong_color})
    rules = {**DEFAULT_QUALITY, **(quality_rules or {})}
    for key in THRESHOLD_SETS:
        given = rules.get(key)
        if given is None or isinstance(given, dict):  # anything else is left for load() to report
            rules[key] = {**DEFAULT_QUALITY[key], **(given or {})}
    _write(folder / "quality.json", rules)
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


def _write(path: Path, data) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _quality(where: Path, raw, model: str) -> str | None:
    """Validate model.json `quality`; required for OpenAI models, else optional."""
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        if is_openai(model):
            raise ValueError(f"{where} needs quality ({', '.join(QUALITIES)}) for an OpenAI image model")
        return None
    if not isinstance(raw, str) or raw.strip().lower() not in QUALITIES:
        raise ValueError(f"{where} quality must be one of: {', '.join(QUALITIES)}")
    return raw.strip().lower()


def _quality_rules(where: Path) -> tuple[dict[str, int | None], dict[str, int | None], int, int]:
    """Parse quality.json: scene_thresholds, reference_thresholds, scene_attempts, reference_attempts."""
    data = _read(where)
    old = [k for k in _RENAMED if k in data]
    if old:
        raise ValueError(f"{where} uses old keys: rename "
                         + ", ".join(f"{k} to {_RENAMED[k]}" for k in old)
                         + " (reference_thresholds also take elements and scene, for the key art)")
    unknown = sorted(set(data) - set(THRESHOLD_SETS) - set(ATTEMPT_KEYS))
    if unknown:
        raise ValueError(f"{where} has unknown keys: {', '.join(unknown)} "
                         f"(thresholds go in {' and '.join(THRESHOLD_SETS)})")
    sets = []
    for key, allowed in THRESHOLD_SETS.items():
        raw = data.get(key)
        if not isinstance(raw, dict):
            raise ValueError(f"{where} needs {key}, an object of thresholds for {', '.join(allowed)}")
        extra = sorted(set(raw) - set(allowed))
        if extra:
            raise ValueError(f"{where} {key} has unknown keys: {', '.join(extra)}")
        thresholds: dict[str, int | None] = {}
        for name in allowed:
            value = raw.get(name)
            if value is not None and (isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 100):
                raise ValueError(f"{where} {key}.{name} must be an integer from 0 to 100, or null")
            thresholds[name] = value
        sets.append(thresholds)
    counts = []
    for key in ATTEMPT_KEYS:
        value = data.get(key, DEFAULT_QUALITY[key])
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise ValueError(f"{where} {key} must be a positive integer")
        counts.append(value)
    return sets[0], sets[1], counts[0], counts[1]
