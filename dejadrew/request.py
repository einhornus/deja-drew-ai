"""Build the image request for one item, deterministically.

The agent writes only the content (`prompt.md`, and an edit instruction).
Everything else is fixed here, so the same inputs always give the same
request and the same cache key.

Images, in the `reference_order` of config.json (an edit's current image first):
    style       for a scene, key_art/image.png once drawn; for anything
                else, and a scene of a project without key art,
                style/reference.png
    background  the image.png of each background element in the
                elements.json of a scene or of the key art
    character   the image.png of each character element, likewise
    sketch      the item's own sketch.png

The request interleaves text and images: an intro line, then for each
image a "# Reference image N of M: <title>" heading and a note on what it is
for, followed by the image itself, with a "---" line closing it off; then "# Rules" (general and type rules),
"# Artistic style" (style/prompt.md), and the content last.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from . import backdrop, project, sizes
from .project import Item
from .style import Style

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
        "Make one new drawing of the scene. Its characters are the ones in "
        "the character reference images, every one of them, plus any the "
        "scene names. Each named element must be recognizably the one in its "
        "reference image: the same character, the same place. Pose, "
        "expression, viewpoint, distance and lighting follow the scene."
    ),
}

# A reference image: (title, note, path). The title names it in its heading,
# the note says what it is for; both come just before the image.
Ref = tuple[str, str, Path]
Part = str | Path  # a text block or an image, in send order

STYLE_REF = (
    "style reference",
    "Shows how pictures in this project are drawn: match its medium, line, palette and rendering. "
    "Only its drawing style carries over. Who and what appear in the picture, and where, come from "
    "the other reference images and the description below.",
)
ELEMENT_NOTES = {
    "character": (
        "Shows how this character looks. This character appears in the new drawing: the same "
        "character, recognizable at a glance, with the same look. Pose, expression and action "
        "follow the description below."
    ),
    "background": (
        "Shows the place where the scene is set. In the new drawing this place is recognizable by "
        "its landmarks, seen from the scene's own viewpoint and framing, which follow the "
        "description below."
    ),
}
KIND_WORDS = {"character": "character", "background": "place"}  # an element kind, as its title names it
SKETCH_REF = ("composition sketch", "Follow its layout, poses and framing, not its rendering.")
EDIT_REF = (
    "the current picture",
    "This is the picture to edit: keep it as it is except for the change asked for at the end.",
)


@dataclass(frozen=True)
class Request:
    """A fully assembled image request: what is sent to the model, plus its hashes."""

    model: str
    quality: str | None
    parts: list[Part]  # text blocks and images, in send order
    images: list[tuple[str, Path]]  # (title, path), in attach order
    size: tuple[int, int]
    native: sizes.Native  # how to ask the model for that size
    input_hash: str  # what the item is drawn from: no seed, no edit
    weak_color: str = "white"  # what transparent images are sent on

    @property
    def text(self) -> str:
        """The request as readable text, each image shown as `[image N: path]` where it is sent."""
        return render(self.parts)

    def cache_key(self, seed: int) -> str:
        return _hash(self.model, self.quality, self.parts, self.size, seed, self.weak_color)

    def describe(self) -> dict:
        return {
            "model": self.model,
            "quality": self.quality,
            "size": {"width": self.size[0], "height": self.size[1]},
            "aspect_ratio": self.native.aspect_ratio,
            "image_size": self.native.tier,
            "weak_color": self.weak_color,
            "images": [{"image": n, "label": label, "path": str(p)} for n, (label, p) in enumerate(self.images, 1)],
            "text": self.text,
            "input_hash": self.input_hash,
        }


def render(parts: list[Part], show=str) -> str:
    """`parts` as readable text: each image as `[image N: <show(path)>]` on the line right
    under its description, then a blank line before the next block."""
    out, n = "", 0
    for part in parts:
        if isinstance(part, Path):
            n += 1
            out += f"\n[image {n}: {show(part)}]"
        else:
            out += ("\n\n" if out else "") + part
    return out


def style_image(project_root: Path, style: Style, it: Item) -> Path:
    """The style reference for `it`: for a scene, the key art once drawn; else style/reference.png.

    Elements and the key art always use style/reference.png: the key art is
    drawn from the elements, so they cannot depend on it.
    """
    key_art = project_root / "key_art" / "image.png"
    if it.kind == "scene" and key_art.is_file():
        return key_art
    return style.reference


def build(project_root: Path, style: Style, it: Item, instruction: str | None = None) -> Request:
    """The request for `it`. With `instruction`, an edit of its current image."""
    style = project.styled(project_root, style, it.dir)
    groups: dict[str, list[Ref]] = {
        "style": [(*STYLE_REF, style_image(project_root, style, it))],
        "background": [],
        "character": [],
        "sketch": [],
    }
    for name in it.elements():
        element = project.item(project_root, f"elements/{name}")
        if not element.image.is_file():
            raise ValueError(f"Element {name} has no image yet: draw it first with draw_element.")
        title = f"{project.display(name)} ({KIND_WORDS[element.kind]})"
        groups[element.kind].append((title, ELEMENT_NOTES[element.kind], element.image))
    if it.sketch.is_file():
        groups["sketch"].append((*SKETCH_REF, it.sketch))
    return _request(style, it.kind, _content(it), groups, instruction, it.image)


def sample(style: Style, subject: str) -> Request:
    """A test subject drawn in the style, with style/reference.png as the style image."""
    if not subject.strip():
        raise ValueError("subject is empty")
    groups = {"style": [(*STYLE_REF, style.reference)]}
    return _request(style, "sample", f"# Subject to draw\n{subject.strip()}", groups)


def _content(it: Item) -> str:
    """The content block (last in the text): the item's prompt with a heading by kind."""
    prompt = it.prompt()
    name = project.display(it.target.split("/")[-1])
    if it.kind == "character":
        return f"# Character to draw: {name}\nAppearance:\n{prompt}"
    if it.kind == "background":
        return f"# Background to draw: {name}\n{prompt}"
    return f"# Scene to draw\n{prompt}"  # a scene or the key art


def _request(
    style: Style,
    kind: str,
    content: str,
    groups: dict[str, list[Ref]],
    instruction: str | None = None,
    current: Path | None = None,
) -> Request:
    """Order the image groups, assemble the parts, and apply the edit and the image cap."""
    refs = [ref for group in style.reference_order for ref in groups.get(group, [])]
    parts = _parts(style, kind, refs, content)
    size = (style.width, style.height)
    native = sizes.native(style.model, *size)
    input_hash = _hash(style.model, style.quality, parts, size, weak_color=style.weak_color)
    if instruction is not None:
        if not instruction.strip():
            raise ValueError("instruction is empty")
        if current is None or not current.is_file():
            raise ValueError("There is no image to edit yet: draw it first.")
        refs = [(*EDIT_REF, current), *refs]
        parts = _parts(style, kind, refs, f"{content}\n\n# Change to make in reference image 1\n{instruction.strip()}")
    images = [(title, path) for title, _, path in refs]
    most = sizes.max_references(style.model)
    limit = min(style.max_reference_images, most)
    if len(images) > limit:
        listed = "; ".join(f"{n}. {title}" for n, (title, _) in enumerate(images, 1))
        why = (f"{style.model} takes at most {most}" if most <= style.max_reference_images
               else f"config.json allows {limit} (max_reference_images; {style.model} takes up to {most})")
        raise ValueError(f"This request attaches {len(images)} images and {why}. Drop {len(images) - limit}, in the order "
                         f"get_guide('reference') gives under \"Too many reference images\". Attached: {listed}")
    return Request(style.model, style.quality, parts, images, size, native, input_hash, style.weak_color)


def _parts(style: Style, kind: str, refs: list[Ref], content: str) -> list[Part]:
    """Each reference as its heading and note, then the image; then rules, style and content.

    A `---` line opens every block that follows an image, so each image is
    closed off from the next description and stays with its own.
    """
    parts: list[Part] = []
    total = len(refs)
    for n, (title, note, path) in enumerate(refs, 1):
        block = f"# Reference image {n} of {total}: {title}\n{note}"
        if n == 1:
            intro = (
                "You get one reference image, right after its description. It is a guide for "
                "one new drawing, described at the end."
                if total == 1
                else f"You get {total} reference images, each right after its description. They are "
                "guides for one new drawing, described at the end."
            )
            block = f"{intro}\n\n{block}"
        else:
            block = f"---\n\n{block}"
        parts += [block, path]
    rules = [RULES] if style.no_text else []
    type_rules = TYPE_RULES.get("scene" if kind == "key_art" else kind)
    if type_rules:
        rules.append(type_rules)
    sections = [f"# Rules\n" + "\n\n".join(rules)] if rules else []
    sections += [f"# Artistic style\n{style.prompt}", content]
    parts.append(("---\n\n" if refs else "") + "\n\n".join(sections))
    return parts


def _hash(model, quality, parts, size, seed=None, weak_color="white") -> str:
    """SHA-256 over the model, quality, parts (text, and image bytes in place), size and (optionally) the seed.

    A transparent image also counts what it is sent on, unless that is white: the hashes of
    images drawn before there was a choice stay the same.
    """
    on = backdrop.key(weak_color)

    def image(path: Path) -> dict:
        entry = {"image": hashlib.sha256(path.read_bytes()).hexdigest()}
        if on != backdrop.WHITE and backdrop.see_through(path):
            entry["on"] = on
        return entry

    payload = {
        "model": model,
        "quality": quality,
        "parts": [
            image(p) if isinstance(p, Path) else {"text": p}
            for p in parts
        ],
        "size": list(size),
    }
    if seed is not None:
        payload["seed"] = seed
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
