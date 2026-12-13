"""A style folder: the look shared by every image of a project.

    prompt.md           style paragraph sent with every request; names no subject
    model.json          {"model", "quality", "max_reference_images", "reference_order"}
    size.json           {"width", "height"}
    normalization.json  `normalize.DrawingStyle` keys plus "enabled",
                        "is_monochrome" and "transparent"
    quality.json        {"thresholds": {style, elements, scene, technical},
                         "attempts", "element_attempts"}
    reference.png       the style in general

`load` parses and validates the folder strictly. `write` creates one,
filling defaults for whatever is not given.
"""

from __future__ import annotations

import json
import math
import shutil
import typing
from dataclasses import asdict, dataclass
from pathlib import Path

from PIL import Image

from .imagegen import is_openai
from .normalize import DrawingStyle

QUALITIES = ("auto", "low", "medium", "high")
GROUPS = ("style", "background", "character", "sketch")
CRITERIA = ("style", "elements", "technical", "scene")  # scoring order

DEFAULT_MODEL = {
    "model": "google/gemini-3-pro-image",
    "quality": None,
    "max_reference_images": 8,
    "reference_order": list(GROUPS),
}
DEFAULT_NORMALIZATION = {"enabled": False, "is_monochrome": False, "transparent": False}
DEFAULT_QUALITY = {
    "thresholds": {"style": 80, "elements": 80, "scene": 80, "technical": 70},
    "attempts": 5,
    "element_attempts": 15,
}

# OpenRouter image_config accepts these ratios. A size is snapped to the
# nearest one and the PNG is cropped to the exact pixels.
_STANDARD = ((1, 1), (2, 3), (3, 2), (3, 4), (4, 3), (4, 5), (5, 4), (9, 16), (16, 9), (21, 9))
_FLAGS = ("enabled", "is_monochrome", "transparent")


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
    drawing: DrawingStyle | None  # None when normalization is disabled
    monochrome: bool
    transparent: bool
    thresholds: dict[str, int | None]
    attempts: int
    element_attempts: int

    @property
    def reference(self) -> Path:
        return self.path / "reference.png"

    def describe(self) -> dict:
        """The parsed files, as JSON, for `get_style`."""
        return {
            "path": str(self.path),
            "prompt": self.prompt,
            "model": _read(self.path / "model.json"),
            "size": {"width": self.width, "height": self.height},
            "normalization": _read(self.path / "normalization.json"),
            "quality": _read(self.path / "quality.json"),
            "reference": str(self.reference),
        }


def portrait_threshold(mark: int) -> int:
    """Appearance bar for an element's own image: `sqrt(mark/100)*100`, stricter than `mark`."""
    return max(0, min(100, round(math.sqrt(mark / 100) * 100)))


def aspect_ratio(width: int, height: int) -> str:
    """Nearest OpenRouter ratio to `width`:`height`."""
    g = math.gcd(width, height)
    if (width // g, height // g) in _STANDARD:
        return f"{width // g}:{height // g}"
    best = min(_STANDARD, key=lambda p: abs(p[0] / p[1] - width / height))
    return f"{best[0]}:{best[1]}"


def parse_size(data, where: str) -> tuple[int, int]:
    """Validate a `{"width", "height"}` object. `where` names the file in errors."""
    if not isinstance(data, dict):
        raise ValueError(f"{where} must be an object with width and height")
    w, h = data.get("width"), data.get("height")
    if not all(isinstance(v, int) and not isinstance(v, bool) and v > 0 for v in (w, h)):
        raise ValueError(f"{where} needs positive integer width and height")
    return w, h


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

    width, height = parse_size(_read(folder / "size.json"), str(folder / "size.json"))
    drawing, monochrome, transparent = _normalization(folder / "normalization.json")
    thresholds, attempts, element_attempts = _quality_rules(folder / "quality.json")
    return Style(
        path=folder,
        prompt=prompt,
        model=model,
        quality=quality,
        max_reference_images=cap,
        reference_order=tuple(order),
        width=width,
        height=height,
        drawing=drawing,
        monochrome=monochrome,
        transparent=transparent,
        thresholds=thresholds,
        attempts=attempts,
        element_attempts=element_attempts,
    )


def write(
    path: str | Path,
    prompt: str,
    width: int,
    height: int,
    model: str,
    quality: str | None,
    reference_image: str | Path,
    normalization: dict | None = None,
    quality_rules: dict | None = None,
) -> Style:
    """Write a style folder (replacing its files) and return it validated."""
    folder = Path(path).expanduser().resolve()
    source = Path(reference_image).expanduser()
    if not source.is_file():
        raise FileNotFoundError(f"No reference image at {source}")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "prompt.md").write_text(prompt.strip() + "\n", encoding="utf-8")
    _write(folder / "model.json", {**DEFAULT_MODEL, "model": model, "quality": quality})
    _write(folder / "size.json", {"width": width, "height": height})
    _write(folder / "normalization.json", {**DEFAULT_NORMALIZATION, **(normalization or {})})
    rules = {**DEFAULT_QUALITY, **(quality_rules or {})}
    rules["thresholds"] = {**DEFAULT_QUALITY["thresholds"], **(rules.get("thresholds") or {})}
    _write(folder / "quality.json", rules)
    target = folder / "reference.png"
    if source.resolve() != target:
        with Image.open(source) as img:
            img.save(target, "PNG")
    return load(folder)


def copy(source: Path, destination: Path) -> None:
    """Copy a style folder, leaving out its samples and its database."""
    shutil.copytree(source, destination, ignore=shutil.ignore_patterns("samples", ".dejadrew"))


def measured(drawing: DrawingStyle) -> dict:
    """The measured keys of a `DrawingStyle`, for normalization.json."""
    full = asdict(drawing)
    return {k: full[k] for k in ("ref_width", "stroke_width", "line_values", "wash_values")}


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


def _quality_rules(where: Path) -> tuple[dict[str, int | None], int, int]:
    """Parse quality.json: thresholds per criterion, attempts, element_attempts."""
    data = _read(where)
    raw = data.get("thresholds") or {}
    if not isinstance(raw, dict):
        raise ValueError(f"{where} thresholds must be an object")
    unknown = sorted(set(raw) - set(CRITERIA))
    if unknown:
        raise ValueError(f"{where} thresholds has unknown keys: {', '.join(unknown)}")
    thresholds: dict[str, int | None] = {}
    for name in CRITERIA:
        value = raw.get(name)
        if value is not None and (isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 100):
            raise ValueError(f"{where} thresholds.{name} must be an integer from 0 to 100, or null")
        thresholds[name] = value
    counts = []
    for key in ("attempts", "element_attempts"):
        value = data.get(key, DEFAULT_QUALITY[key])
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise ValueError(f"{where} {key} must be a positive integer")
        counts.append(value)
    return thresholds, counts[0], counts[1]


def _normalization(where: Path) -> tuple[DrawingStyle | None, bool, bool]:
    """Parse normalization.json: the DrawingStyle (None when disabled), monochrome, transparent."""
    raw = dict(_read(where))
    flags = {}
    for key in _FLAGS:
        value = raw.pop(key, DEFAULT_NORMALIZATION[key])
        if not isinstance(value, bool):
            raise ValueError(f"{where} {key} must be true or false")
        flags[key] = value
    hints = typing.get_type_hints(DrawingStyle)
    unknown = sorted(set(raw) - set(hints))
    if unknown:
        raise ValueError(f"{where} has unknown keys: {', '.join(unknown)}")
    drawing = DrawingStyle(**{k: _coerce(where, k, v, hints[k]) for k, v in raw.items()})
    _check(where, drawing)
    return (drawing if flags["enabled"] else None), flags["is_monochrome"], flags["transparent"]


def _number(where: Path, key: str, raw) -> float:
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise ValueError(f"{where} {key} must be a number")
    return float(raw)


def _coerce(where: Path, key: str, raw, annotation):
    if annotation is int:
        if isinstance(raw, bool) or not isinstance(raw, int) or raw <= 0:
            raise ValueError(f"{where} {key} must be a positive integer")
        return raw
    if typing.get_origin(annotation) is tuple:
        args = typing.get_args(annotation)
        count = None if not args or args[-1] is Ellipsis else len(args)
        if not isinstance(raw, list) or not raw or (count is not None and len(raw) != count):
            size = f"{count} numbers" if count else "a non-empty list of numbers"
            raise ValueError(f"{where} {key} must be {size}")
        return tuple(_number(where, key, item) for item in raw)
    return _number(where, key, raw)


def _check(where: Path, s: DrawingStyle) -> None:
    """Range checks on a DrawingStyle loaded from normalization.json."""
    def fail(message: str):
        raise ValueError(f"{where} {message}")

    if not 0.0 < s.bg <= 1.0:
        fail("bg must be between 0 and 1")
    if not 0.0 <= s.ink_threshold < s.bg:
        fail("ink_threshold must be from 0 up to bg")
    if s.wash_radius <= 0 or s.stroke_width <= 0:
        fail("wash_radius and stroke_width must be positive")
    if s.max_width_change < 0:
        fail("max_width_change must be non-negative")
    for name in ("line_threshold", "wash_threshold"):
        if not 0.0 <= getattr(s, name) < 1.0:
            fail(f"{name} must be from 0 up to 1")
    for q, v in (("line_quantiles", "line_values"), ("wash_quantiles", "wash_values")):
        qs, vs = getattr(s, q), getattr(s, v)
        if len(qs) != len(vs):
            fail(f"{q} and {v} must be the same length (default quantiles have {len(qs)})")
        if any(x <= 0 or x >= 1 for x in qs) or any(a >= b for a, b in zip(qs, qs[1:])):
            fail(f"{q} must increase strictly inside 0 to 1")
        if any(x < 0 or x > 1 for x in vs):
            fail(f"{v} must be from 0 to 1")
    for name in ("width_strength", "line_strength", "wash_strength"):
        if not 0.0 <= getattr(s, name) <= 1.0:
            fail(f"{name} must be from 0 to 1")
    for name in ("width_ratio_limits", "slope_limits"):
        lo, hi = getattr(s, name)
        if lo <= 0 or lo > hi:
            fail(f"{name} must be a positive low, high pair")
    lo, hi = s.density_guard
    if lo < 0 or hi > 1 or lo >= hi:
        fail("density_guard must be a low, high pair inside 0 to 1")
    near, far = s.snap
    if near < 0 or far <= near:
        fail("snap must be a near, far pair with near < far")
