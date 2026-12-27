"""What is put behind a transparent image before a model sees it.

Clients and vision models disagree on what is behind a transparent pixel (white, black, or the
colour stored in it), so none is ever sent one. Two settings of output.json choose the backdrop:

    weak_color    behind references sent to the image model, and the first panel of `sheet`:
                  a colour, or "checkboard" for a pattern of white and light gray squares
    strong_color  the second panel of `sheet`: a colour the subject does not have

A colour is a name ("magenta") or a hex value ("#ff00ff").
"""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
from PIL import Image, ImageColor

CHECKBOARD = "checkboard"
SQUARE = 16  # px, the side of a checkboard square
SHADES = (255, 204)  # the two grays of the checkboard
GAP = 16  # px between the two panels of `sheet`


def rgb(value: str) -> tuple[int, int, int]:
    """The colour `value` names. Raises ValueError."""
    try:
        found = ImageColor.getrgb(value.strip())
    except (ValueError, AttributeError):
        found = ()
    if len(found) != 3:
        raise ValueError(f"{value!r} is not an opaque colour: use a name such as magenta or a hex value such as #ff00ff")
    return found


def key(value: str) -> str:
    """One spelling per backdrop: white, White and #fff are the same."""
    return CHECKBOARD if value == CHECKBOARD else "#%02x%02x%02x" % rgb(value)


WHITE = key("white")


def see_through(source: Path | bytes) -> bool:
    """Whether an image file has a transparency channel. Reads only its header."""
    with Image.open(io.BytesIO(source) if isinstance(source, bytes) else source) as img:
        return "A" in img.getbands() or "transparency" in img.info


def flatten(img: Image.Image, colour: str = "white") -> Image.Image:
    """`img` as an opaque RGB image on `colour`."""
    img = img.convert("RGBA")
    if colour == CHECKBOARD:
        y, x = np.indices((img.height, img.width)) // SQUARE
        gray = np.where((x + y) % 2, SHADES[1], SHADES[0]).astype(np.uint8)
        flat = Image.fromarray(gray).convert("RGB")
    else:
        flat = Image.new("RGB", img.size, rgb(colour))
    flat.paste(img, mask=img.getchannel("A"))
    return flat


def sheet(img: Image.Image, weak: str, strong: str) -> tuple[Image.Image, str]:
    """The picture to score a transparent image from, and a note on how to read it.

    Two panels: on `weak`, as image models get it, and on `strong`, where halos, holes and
    leftover background show.
    """
    stacked = img.width > img.height
    step = (0, img.height + GAP) if stacked else (img.width + GAP, 0)
    out = Image.new("RGB", (img.width + step[0], img.height + step[1]), (128, 128, 128))
    for n, colour in enumerate((weak, strong)):
        out.paste(flatten(img, colour), (step[0] * n, step[1] * n))
    first, second = ("top", "bottom") if stacked else ("left", "right")
    where = "a checkboard pattern" if weak == CHECKBOARD else weak
    return out, (f"This image has a transparent background. The picture shows it twice: on {where} ({first}) and on "
                 f"{strong} ({second}). Judge the drawing on {where}; use {strong} only to check the cut-out. The file "
                 "holds the image once, without either.")
