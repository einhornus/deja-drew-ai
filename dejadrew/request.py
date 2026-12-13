"""Build the image request for one item, deterministically.

The agent writes only the content (`prompt.md`, and an edit instruction).
Everything else is fixed here, so the same inputs always give the same
request and the same cache key.

Images, in the style's `reference_order` (an edit's current image first):
    style       key_art/image.png, else style/reference.png (key art itself
                always uses style/reference.png)
    background  the image.png of each background element of a scene
    character   the image.png of each character element of a scene
    sketch      the item's own sketch.png

Text: one label line per image, the general rules, the type rules,
"Artistic style:" and style/prompt.md, then the content last.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from . import project
from .project import Item
from .style import Style, aspect_ratio

RULES = (
    "No text of any kind anywhere in the image: no letters, words, numbers, "
    "titles, captions, speech bubbles, signatures, monograms, logos, or "
    "watermarks, and no pseudo-writing on signs, books, or banners."
)

TYPE_RULES = {
    "character": (
        "Draw a generic appearance sheet of this one character: a single "
        "standing figure, three-quarter or full body, face clearly visible, "
        "neutral pose, plain uncluttered background. This is their typical "
        "look, not a scene from a story. Follow the big facts in the "
        "appearance: colours, build, hair or coat, and the clothes named. "
        "Do not invent a different colour or costume, and do not add marks "
        "the appearance does not mention. No other figures."
    ),
    "background": (
        "Draw this place as an empty environment, a setting where scenes will "
        "take place: no people, animals or characters in it. Show it clearly "
        "and whole. Follow the big facts in the description, and do not add "
        "landmarks it does not mention."
    ),
    "scene": (
        "Draw each named element as it looks in its reference image: a "
        "character keeps the same design, proportions, colours and clothing; "
        "a background is the same place. Pose, expression, viewpoint, "
        "distance and lighting follow the scene."
    ),
}

STYLE_LABEL = (
    "the style reference, for style only: match its medium, line, palette and "
    "rendering; do not copy its subject, characters or composition"
)
SKETCH_LABEL = "a composition sketch: follow its layout, poses and framing, not its rendering"
EDIT_LABEL = "the current picture to edit: keep it as it is except for the change asked for at the end"


@dataclass(frozen=True)
class Request:
    """A fully assembled image request: what is sent to the model, plus its hashes."""

    model: str
    quality: str | None
    text: str
    images: list[tuple[str, Path]]  # (label, path), in attach order
    size: tuple[int, int]
    input_hash: str  # what the item is drawn from: no seed, no edit

    @property
    def aspect_ratio(self) -> str:
        return aspect_ratio(*self.size)

    def cache_key(self, seed: int) -> str:
        return _hash(self.model, self.quality, self.text, [p for _, p in self.images], self.size, seed)

    def describe(self) -> dict:
        return {
            "model": self.model,
            "quality": self.quality,
            "size": {"width": self.size[0], "height": self.size[1]},
            "aspect_ratio": self.aspect_ratio,
            "images": [{"image": n, "label": label, "path": str(p)} for n, (label, p) in enumerate(self.images, 1)],
            "text": self.text,
            "input_hash": self.input_hash,
        }


def style_image(project_root: Path, style: Style, it: Item) -> Path:
    """The style reference for `it`: the key art once drawn, else style/reference.png."""
    key_art = project_root / "key_art" / "image.png"
    if it.kind != "key_art" and key_art.is_file():
        return key_art
    return style.reference


def build(project_root: Path, style: Style, it: Item, instruction: str | None = None) -> Request:
    """The request for `it`. With `instruction`, an edit of its current image."""
    groups: dict[str, list[tuple[str, Path]]] = {
        "style": [(STYLE_LABEL, style_image(project_root, style, it))],
        "background": [],
        "character": [],
        "sketch": [],
    }
    for name in it.elements():
        element = project.item(project_root, f"elements/{name}")
        if not element.image.is_file():
            raise ValueError(f"Element {name} has no image yet: draw it first with draw_element.")
        groups[element.kind].append((f"{project.display(name)} ({element.kind})", element.image))
    if it.sketch.is_file():
        groups["sketch"].append((SKETCH_LABEL, it.sketch))
    return _request(style, it.kind, _content(it), groups, project.size(project_root, style, it), instruction, it.image)


def sample(style: Style, subject: str) -> Request:
    """A test subject drawn in the style, with style/reference.png as the style image."""
    if not subject.strip():
        raise ValueError("subject is empty")
    groups = {"style": [(STYLE_LABEL, style.reference)]}
    return _request(style, "sample", f"Subject to draw:\n{subject.strip()}", groups, (style.width, style.height))


def _content(it: Item) -> str:
    """The content block (last in the text): the item's prompt with a heading by kind."""
    prompt = it.prompt()
    name = project.display(it.target.split("/")[-1])
    if it.kind == "character":
        return f"Character to draw: {name}.\nAppearance:\n{prompt}"
    if it.kind == "background":
        return f"Background to draw: {name}.\n{prompt}"
    if it.kind == "scene":
        return f"Scene to draw:\n{prompt}"
    return f"Picture to draw:\n{prompt}"


def _request(
    style: Style,
    kind: str,
    content: str,
    groups: dict[str, list[tuple[str, Path]]],
    size: tuple[int, int],
    instruction: str | None = None,
    current: Path | None = None,
) -> Request:
    """Order the image groups, assemble the text, and apply the edit and the image cap."""
    images = [entry for group in style.reference_order for entry in groups.get(group, [])]
    text = _text(style, kind, images, content)
    input_hash = _hash(style.model, style.quality, text, [p for _, p in images], size)
    if instruction is not None:
        if not instruction.strip():
            raise ValueError("instruction is empty")
        if current is None or not current.is_file():
            raise ValueError("There is no image to edit yet: draw it first.")
        images = [(EDIT_LABEL, current), *images]
        text = _text(style, kind, images, f"{content}\n\nChange to make in image 1:\n{instruction.strip()}")
    if len(images) > style.max_reference_images:
        listed = "; ".join(f"{n}. {label}" for n, (label, _) in enumerate(images, 1))
        raise ValueError(
            f"This request attaches {len(images)} images and style/model.json allows "
            f"{style.max_reference_images}. Drop {len(images) - style.max_reference_images}: remove "
            f"elements from elements.json or the sketch, or raise max_reference_images. Attached: {listed}"
        )
    return Request(style.model, style.quality, text, images, size, input_hash)


def _text(style: Style, kind: str, images: list[tuple[str, Path]], content: str) -> str:
    """Join image labels, general rules, type rules, the style paragraph and the content."""
    parts = []
    if images:
        parts.append("\n".join(f"Image {n} is {label}." for n, (label, _) in enumerate(images, 1)))
    parts.append(RULES)
    if kind in TYPE_RULES:
        parts.append(TYPE_RULES[kind])
    parts.append(f"Artistic style:\n{style.prompt}")
    parts.append(content)
    return "\n\n".join(parts)


def _hash(model, quality, text, paths, size, seed=None) -> str:
    """SHA-256 over the model, quality, text, image bytes, size and (optionally) the seed."""
    payload = {
        "model": model,
        "quality": quality,
        "text": text,
        "images": [hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths],
        "size": list(size),
    }
    if seed is not None:
        payload["seed"] = seed
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
