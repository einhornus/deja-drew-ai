"""Image generation through OpenRouter: one raw HTTP call (`post`, which `background.py` shares), no SDK.

Every image model OpenRouter serves on chat completions answers with
`message.images`, so one request shape covers them all; only `modalities`
differs. Many image models are served only on `/api/v1/images`, which has no
interleaved content, and answer 404 here. `MODELS.md` lists the ones that work.
The request is one user message whose content interleaves text blocks and
images, in the order given.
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

# 400 (moderation / content policy), 403 (flagged input), 451 (unavailable for legal reasons)
_BLOCK_STATUSES = {400, 403, 451}


class ImageGenError(RuntimeError):
    """`blocked` is True when the model refused this prompt (moderation, no
    image returned): a different prompt may pass. False for auth, credit,
    rate-limit and server errors, where rewording changes nothing."""

    def __init__(self, message: str, blocked: bool = False):
        super().__init__(message)
        self.blocked = blocked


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


def _data_url(path: Path, weak_color: str = "white") -> str:
    """A reference image as a base64 `data:` URL for the request body.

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
    return f"data:{media_type};base64,{base64.b64encode(data).decode('ascii')}"


def message_content(parts: Sequence[str | Path], weak_color: str = "white") -> list[dict]:
    """The user message content for `parts`, checking the request layout first.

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
    return [
        {"type": "image_url", "image_url": {"url": _data_url(p, weak_color)}} if isinstance(p, Path) else {"type": "text", "text": p}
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
        raise ImageGenError(f"{model} failed ({r.status_code}): {r.text[:400]}", blocked=r.status_code in _BLOCK_STATUSES)
    data = r.json()
    if data.get("error"):
        error = data["error"]
        code = error.get("code") if isinstance(error, dict) else None
        raise ImageGenError(f"{model} failed: {str(error)[:400]}", blocked=code in _BLOCK_STATUSES)
    return data


def cost(data: dict) -> float | None:
    """The cost in credits an OpenRouter answer reports, or None."""
    value = (data.get("usage") or {}).get("cost")
    return float(value) if isinstance(value, (int, float)) else None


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
    data = post(URL, body, timeout)
    message = ((data.get("choices") or [{}])[0]).get("message") or {}
    found = message.get("images") or []
    if not found:
        said = (message.get("content") or "").strip()[:400]
        raise ImageGenError(f"{model} returned no image. Model said: {said or '(nothing)'}", blocked=True)
    return _download(found[0]["image_url"]["url"], timeout), cost(data)
