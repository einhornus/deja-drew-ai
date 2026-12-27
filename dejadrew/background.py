"""Background removal: the step behind `"bg_removal": true` in a style's config.json.

`draw.py` calls `remove` first, on the image as the model drew it, before
normalization; `style.write` calls it on the reference. The work is done by Recraft's
background removal model on OpenRouter, which keeps the main subject and clears the rest.
It is billed per image, so every cut-out is kept in the store.
"""

from __future__ import annotations

import base64
import hashlib
import io

import numpy as np
from PIL import Image

from . import imagegen
from .store import Store

URL = "https://openrouter.ai/api/v1/images"
MODEL = "recraft/remove-background"
MIN_SIDE = 256  # px, the shortest side the model accepts
MAX_PIXELS = 16_777_216  # the largest image it accepts
ALPHA_NOISE = 12  # the model leaves cleared areas up to this alpha, and solid ones this far below 255


def check_size(width: int, height: int) -> None:
    """Raise ValueError when the model does not take an image of this size: it is never resized to fit."""
    if min(width, height) < MIN_SIDE or width * height > MAX_PIXELS:
        raise ValueError(f"The background of a {width}x{height} image cannot be removed: {MODEL} takes sides of at least "
                         f"{MIN_SIDE} px and at most {MAX_PIXELS / 1e6:.1f} megapixels, and DejaDrew never resizes an "
                         "image. Use another size, or set bg_removal to false in config.json.")


def remove(img: Image.Image, db: Store) -> tuple[Image.Image, float | None]:
    """RGBA copy of the RGB image `img`, same size, whose background is transparent, and what it cost.

    The cost is in credits: 0 when `db` already holds the cut-out of this image, None when
    OpenRouter did not report it. Raises `imagegen.ImageGenError`, and ValueError for a size
    the model does not take.
    """
    check_size(*img.size)
    img = img.convert("RGB")
    key = hashlib.sha256(f"{MODEL} {img.size} ".encode() + img.tobytes()).hexdigest()
    with db.drawing(key):  # a repeated call waits here for the first one, then finds its cut-out
        data, cost = db.cutout(key), 0.0
        if data is None:
            data, cost = _request(img)
            db.put_cutout(key, data, cost)
    return _clean(data, img.size), cost


def _request(img: Image.Image) -> tuple[bytes, float | None]:
    """The model's cut-out of `img`, as image bytes, and its cost."""
    buffer = io.BytesIO()
    img.save(buffer, "PNG")
    url = f"data:image/png;base64,{base64.b64encode(buffer.getvalue()).decode('ascii')}"
    data = imagegen.post(URL, {"model": MODEL, "input_references": [{"type": "image_url", "image_url": {"url": url}}]})
    found = data.get("data") or []
    if not found or not found[0].get("b64_json"):
        raise imagegen.ImageGenError(f"{MODEL} returned no image.")
    return base64.b64decode(found[0]["b64_json"]), imagegen.cost(data)


def _clean(data: bytes, size: tuple[int, int]) -> Image.Image:
    """The cut-out in `data`, which must be of `size`, its almost clear and almost solid pixels made fully so."""
    img = Image.open(io.BytesIO(data)).convert("RGBA")
    if img.size != size:
        raise imagegen.ImageGenError(f"{MODEL} returned {img.width}x{img.height} for a {size[0]}x{size[1]} image.")
    rgba = np.array(img)
    alpha = (rgba[..., 3].astype(np.float32) - ALPHA_NOISE) / (255 - 2 * ALPHA_NOISE)
    rgba[..., 3] = (alpha.clip(0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
    return whiten(Image.fromarray(rgba))


def whiten(img: Image.Image) -> Image.Image:
    """The RGBA image with its cleared pixels white.

    The removal model leaves the old background in their colour: a
    viewer that ignores transparency would show it.
    """
    rgba = np.array(img)
    rgba[rgba[..., 3] == 0] = (255, 255, 255, 0)
    return Image.fromarray(rgba)
