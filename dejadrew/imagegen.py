"""Image generation through OpenRouter: one raw HTTP call (`post`, which `background.py` shares), no SDK.

Every image model OpenRouter serves on chat completions answers with
`message.images`, so one request shape covers them all; only `modalities`
differs. Many image models are served only on `/api/v1/images`, which has no
interleaved content, and answer 404 here. `MODELS.md` lists the ones that work.
The request is one user message whose content interleaves text blocks and
images, in the order given.

Providers limit the size of a request and few say so: Seedream answers 400 "Unsupported image
URL scheme". So when a request with more than `COMPACT_BYTES` of images is refused, `generate`
sends it once more with compact copies of them (`compact`). The files are never changed.

Caching is the caller's job (`store.Store`).
"""

from __future__ import annotations

import base64
import io
from collections.abc import Sequence
from pathlib import Path

import httpx
from PIL import Image, ImageOps

from . import backdrop, config

URL = "https://openrouter.ai/api/v1/chat/completions"

_MEDIA_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}

# Seedream drew from 5.8 MB of reference files and refused 6.6 MB (base64 adds a third), 2026-12-27.
COMPACT_BYTES = 5_500_000
_COMPACT_SIDES = (None, 2048, 1536, 1024, 768)  # px, the longest side to try, None for full size
_TOO_BIG_STATUSES = {400, 413}  # what a request that is too big may be answered with

# 400 (moderation / content policy), 403 (flagged input), 451 (unavailable for legal reasons)
_BLOCK_STATUSES = {400, 403, 451}


class ImageGenError(RuntimeError):
    """`blocked` is True when the model refused this prompt (moderation, no
    image returned): a different prompt may pass. False for auth, credit,
    rate-limit and server errors, where rewording changes nothing.
    `status` is the HTTP or error code of the answer, when there is one."""

    def __init__(self, message: str, blocked: bool = False, status: int | None = None):
        super().__init__(message)
        self.blocked = blocked
        self.status = status


def is_openai(model: str) -> bool:
    """True when `model` is an OpenRouter OpenAI slug, such as `openai/gpt-5.4-image-2`."""
    return model.split("/", 1)[0].lower() == "openai"


def modalities(model: str) -> list[str]:
    """The `modalities` to ask of `model`. Google's and OpenAI's chat image models
    also write text; the others only draw, and answer 404 when text is asked for."""
    return ["image", "text"] if model.split("/", 1)[0].lower() in ("google", "openai") else ["image"]


def decode(data: bytes) -> Image.Image:
    """Bytes -> upright RGB image, transparency flattened onto white."""
    img = Image.open(io.BytesIO(data))
    img.load()
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA", "P"):
        return backdrop.flatten(img)
    return img.convert("RGB")


def _encoded(path: Path, weak_color: str = "white") -> tuple[str, bytes]:
    """A reference image as it is sent: its media type and bytes.

    One with transparency, such as an image whose background was removed, is sent on
    `weak_color`: models differ in what they put behind it, and black is common.
    """
    media_type = _MEDIA_TYPES.get(path.suffix.lower())
    if media_type is None:
        raise ImageGenError(f"Unsupported reference image type: {path}")
    data = path.read_bytes()
    if backdrop.see_through(data):
        buffer = io.BytesIO()
        with Image.open(io.BytesIO(data)) as img:
            backdrop.flatten(ImageOps.exif_transpose(img), weak_color).save(buffer, "PNG")
        media_type, data = "image/png", buffer.getvalue()
    return media_type, data


def compact(images: list[tuple[str, bytes]]) -> list[tuple[str, bytes]]:
    """Copies of the encoded `images` that take at most `COMPACT_BYTES` together.

    JPEG at full size when that is enough, else the largest of `_COMPACT_SIDES` that fits, the
    same for every image. An image whose copy would be no smaller is kept. Always the same for the same images.
    """
    opened = [decode(data) for _, data in images]
    copies = images
    for side in _COMPACT_SIDES:
        copies = []
        for original, img in zip(images, opened, strict=True):
            if side:
                img = img.copy()
                img.thumbnail((side, side), Image.Resampling.LANCZOS)
            buffer = io.BytesIO()
            img.save(buffer, "JPEG", quality=95, subsampling=0)
            copy = ("image/jpeg", buffer.getvalue())
            copies.append(copy if len(copy[1]) < len(original[1]) else original)
        if _bytes(copies) <= COMPACT_BYTES:
            break
    return copies


def _bytes(images: list[tuple[str, bytes]]) -> int:
    return sum(len(data) for _, data in images)


def message_content(parts: Sequence[str | Path], weak_color: str = "white", small: bool = False) -> list[dict]:
    """The user message content for `parts`, checking the request layout first.

    With `small`, the images are sent as `compact` copies when they are over `COMPACT_BYTES`.

    Every image must come right after a text block that describes it, and
    the request must end with text (the rules, style and content). A request
    that breaks this is a bug in its assembly (`request._parts`), so it is
    refused before anything is sent.
    """
    if not parts or not isinstance(parts[-1], str):
        raise ValueError("Malformed image request: it must end with a text block.")
    for n, part in enumerate(parts):
        if isinstance(part, Path) and (n == 0 or not isinstance(parts[n - 1], str) or not parts[n - 1].strip()):
            raise ValueError(f"Malformed image request: image {part} has no description right before it.")
        if not isinstance(part, (str, Path)):
            raise ValueError(f"Malformed image request: unexpected part {part!r}.")
    images = [_encoded(p, weak_color) for p in parts if isinstance(p, Path)]
    if small and _bytes(images) > COMPACT_BYTES:
        images = compact(images)
    urls = iter([f"data:{kind};base64,{base64.b64encode(data).decode('ascii')}" for kind, data in images])
    return [
        {"type": "image_url", "image_url": {"url": next(urls)}} if isinstance(p, Path) else {"type": "text", "text": p}
        for p in parts
    ]


def post(url: str, body: dict, timeout: float = 300.0) -> dict:
    """POST `body` to an OpenRouter endpoint with the user's key. Returns the JSON answer.

    Raises `ImageGenError` for a missing key, a connection problem and an error answer.
    """
    model = body["model"]
    key = config.api_key()
    if not key:
        raise ImageGenError(f"No OpenRouter key. Ask the user to run this in their own terminal, then draw again: "
                            f"{config.key_command()} (it asks for the key and stores it). Do not ask for the key in the chat.")
    headers = {"Authorization": f"Bearer {key}", "HTTP-Referer": config.APP_URL, "X-Title": config.APP_TITLE}
    try:
        r = httpx.post(url, headers=headers, json=body, timeout=timeout, follow_redirects=True)
    except httpx.HTTPError as exc:
        raise ImageGenError(f"{model} failed: no answer from OpenRouter ({exc!r})") from exc
    if r.status_code >= 400:
        raise ImageGenError(f"{model} failed ({r.status_code}): {r.text[:400]}", blocked=r.status_code in _BLOCK_STATUSES,
                            status=r.status_code)
    data = r.json()
    if data.get("error"):
        error = data["error"]
        code = error.get("code") if isinstance(error, dict) else None
        raise ImageGenError(f"{model} failed: {str(error)[:400]}", blocked=code in _BLOCK_STATUSES, status=code)
    return data


def cost(data: dict) -> float | None:
    """The cost in credits an OpenRouter answer reports, or None."""
    value = (data.get("usage") or {}).get("cost")
    return float(value) if isinstance(value, (int, float)) else None


def _too_big(exc: ImageGenError) -> ImageGenError:
    """`exc`, with what to do about it when it says that the request is too big (413)."""
    if exc.status != 413:
        return exc
    return ImageGenError(f"{exc}. The request is too big even with compact copies of its reference images. Do not shrink or "
                         "replace image files: attach fewer (get_guide('reference'), \"Too many reference images\").",
                         status=413)


def _download(url: str, timeout: float) -> bytes:
    """The bytes of a returned image, from a `data:` URL or over HTTP."""
    if url.startswith("data:"):
        return base64.b64decode(url.split(",", 1)[1])
    r = httpx.get(url, timeout=timeout, follow_redirects=True)
    r.raise_for_status()
    return r.content


def generate(
    model: str,
    parts: Sequence[str | Path],
    aspect_ratio: str,
    seed: int,
    quality: str | None = None,
    weak_color: str = "white",
    image_size: str | None = None,
    timeout: float = 300.0,
) -> tuple[bytes, float | None]:
    """One image. Returns its bytes and the cost in credits (None when not reported).

    `parts` is the message content in order: a `str` is a text block, a
    `Path` an attached image, sent on `weak_color` when it is transparent.
    `aspect_ratio` and `image_size` are how `sizes.native` says to ask for a size.

    Raises `ImageGenError`; `blocked` tells a refusal from other failures.
    """
    content = message_content(parts, weak_color)
    body: dict = {
        "model": model,
        "messages": [{"role": "user", "content": content}],
        "modalities": modalities(model),
        "image_config": {"aspect_ratio": aspect_ratio},
        "seed": seed,
        "usage": {"include": True},
    }
    if image_size:
        body["image_config"]["image_size"] = image_size
    if quality and is_openai(model):
        body["image_config"]["quality"] = quality
    try:
        data = post(URL, body, timeout)
    except ImageGenError as exc:  # a refused request is not billed
        smaller = message_content(parts, weak_color, small=True) if exc.status in _TOO_BIG_STATUSES else content
        if smaller == content:
            raise _too_big(exc) from exc
        body["messages"][0]["content"] = smaller
        try:
            data = post(URL, body, timeout)
        except ImageGenError as again:
            raise _too_big(again) from again
    message = ((data.get("choices") or [{}])[0]).get("message") or {}
    found = message.get("images") or []
    if not found:
        said = (message.get("content") or "").strip()[:400]
        raise ImageGenError(f"{model} returned no image. Model said: {said or '(nothing)'}", blocked=True)
    return _download(found[0]["image_url"]["url"], timeout), cost(data)
