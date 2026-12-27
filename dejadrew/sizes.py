"""The sizes each image model can draw.

DejaDrew never rescales or crops an image, so the `width` and `height` of config.json must be
a size the model draws by itself: anything else is refused before the model is paid. OpenRouter
does not publish these sizes, so they are kept here; `MODELS.md` shows them with their prices.
"""

from __future__ import annotations

from typing import NamedTuple

_RATIOS = ("1:1", "5:4", "4:3", "3:2", "16:9", "21:9")  # the columns below; the narrow ones are these turned
_WIDE = "21:9"  # has no turned version

_GEMINI = {
    "1K": "1024x1024 1152x928 1200x896 1264x848 1376x768 1584x672",
    "2K": "2048x2048 2304x1856 2400x1792 2528x1696 2752x1536 3168x1344",
    "4K": "4096x4096 4608x3712 4800x3584 5056x3392 5504x3072 6336x2688",
}
_SEEDREAM = {
    "2K": "2048x2048 2250x1800 2304x1728 2496x1664 2560x1440 3024x1296",
    "4K": "4096x4096 4096x3277 4096x3072 4096x2730 4096x2304 4096x1756",
}
_FLUX = {"": "1920x1920 1920x1536 1920x1440 1920x1280 1920x1072 1920x816"}
_RIVERFLOW = {
    "1K": "1024x1024 1120x896 1152x864 1248x832 1280x720 1512x648",
    "2K": "2048x2048 2240x1792 2304x1728 2496x1664 2560x1440 3024x1296",
    "4K": "4096x4096 4480x3584 4608x3456 4992x3328 5120x2880 6048x2592",
}


def _only(tiers: dict[str, str], *names: str) -> dict[str, str]:
    return {name: tiers[name] for name in names}


# model -> size tier (`image_config.image_size`) -> its sizes. The first tier is what the model
# draws when no tier is asked for.
_MODELS = {
    "google/gemini-3-pro-image": _only(_GEMINI, "1K", "2K"),
    "google/gemini-nano-banana-3": {
        "1K": "1024x1024 1120x895 1152x864 1248x832 1344x756 1493x640",
        "2K": "2048x2048 2272x1817 2336x1752 2496x1664 2720x1530 3061x1312",
        "4K": "4096x4096 4544x3634 4672x3504 4992x3328 5440x3060 6122x2624",
        "8K": "8192x8192 9088x7268 9344x7008 9984x6656 10880x6120 12244x5248",
    },
    "google/gemini-nano-banana-2.1": _GEMINI,
    "google/gemini-3.1-flash-image": _GEMINI,
    "google/gemini-3.1-flash-lite-image": _only(_GEMINI, "1K"),
    "google/gemini-2.5-flash-image": {"": "1024x1024 1152x896 1184x864 1248x832 1344x768 1536x672"},
    "openai/gpt-5.4-image-2": {
        "1K": "1024x1024 1120x896 1152x864 1248x832 1280x720 1568x672",
        "2K": "2048x2048 2240x1792 2304x1728 2496x1664 2560x1440 3024x1296",
    },
    "bytedance-seed/seedream-5-0-flash": _only(_SEEDREAM, "2K"),
    "bytedance-seed/seedream-5-0-lite": _SEEDREAM,
    "bytedance-seed/seedream-4.5": _SEEDREAM,
    "bytedance-seed/seedream-5-5": _only(_SEEDREAM, "2K"),
    "bytedance-seed/seedream-5-0-pro": _only(_SEEDREAM, "2K"),
    "black-forest-labs/flux.2-klein-4b": _FLUX,
    "black-forest-labs/flux.2-pro": _FLUX,
    "black-forest-labs/flux.2-flex": _FLUX,
    "black-forest-labs/flux.2-max": {"": "2048x2048 2048x1632 2048x1536 2048x1360 2048x1136 2048x880"},
    "sourceful/riverflow-v2.5-fast": {
        "1K": "1024x1024 960x768 1024x768 1152x768 1024x576 1344x576",
        "2K": "2048x2048 1920x1536 2048x1536 2304x1536 2048x1152 2688x1152",
    },
    "sourceful/riverflow-v2.5-pro": {
        "1K": "1024x1024 1120x896 1152x864 1248x832 1280x720 1456x624",
        "2K": "2048x2048 2240x1792 2304x1728 2496x1664 2560x1440 3024x1296",
        "4K": "2880x2880 3200x2560 3264x2448 3504x2336 3840x2160 3808x1632",
    },
    "sourceful/riverflow-v2.6-pro": _RIVERFLOW,
    "sourceful/riverflow-v2.7-pro": _RIVERFLOW,
}

MODELS = tuple(_MODELS)  # every supported model

# The most reference images each model takes in one request ("Max refs" in MODELS.md).
_MAX_REFERENCES = {
    "google/gemini-2.5-flash-image": 4,  # OpenRouter lists 3, but 4 worked
    "openai/gpt-5.4-image-2": 16,
    "bytedance-seed/seedream-5-5": 10,
    "black-forest-labs/flux.2-klein-4b": 4,
    "black-forest-labs/flux.2-pro": 8,
    "black-forest-labs/flux.2-flex": 8,
    "black-forest-labs/flux.2-max": 8,
    "sourceful/riverflow-v2.5-fast": 4,
    "sourceful/riverflow-v2.5-pro": 10,
    "sourceful/riverflow-v2.6-pro": 10,
    "sourceful/riverflow-v2.7-pro": 10,
}


def max_references(model: str) -> int:
    """The most reference images `model` takes in one request."""
    return _MAX_REFERENCES.get(model, 14)


class Native(NamedTuple):
    """How to ask a model for one of its sizes."""

    aspect_ratio: str
    tier: str | None  # `image_config.image_size`; None for the tier the model draws by default


def of(model: str) -> dict[tuple[int, int], Native]:
    """Every size `model` can draw, as (width, height). Raises ValueError for a model not listed."""
    if model not in _MODELS:
        raise ValueError(f"DejaDrew cannot draw with {model}. The models it supports: {', '.join(_MODELS)}.")
    found: dict[tuple[int, int], Native] = {}
    for n, (tier, row) in enumerate(_MODELS[model].items()):
        for ratio, size in zip(_RATIOS, row.split(), strict=True):
            width, height = map(int, size.split("x"))
            a, b = ratio.split(":")
            found[width, height] = Native(ratio, tier if n else None)
            if ratio not in ("1:1", _WIDE):
                found[height, width] = Native(f"{b}:{a}", tier if n else None)
    return found


def native(model: str, width: int, height: int) -> Native:
    """How to ask `model` for `width`x`height`. Raises ValueError, listing its sizes, when it cannot draw that."""
    known = of(model)
    if (width, height) in known:
        return known[width, height]
    near = sorted(known, key=lambda s: (abs(s[0] / s[1] - width / height), abs(s[0] * s[1] - width * height)))
    rest = ", ".join(f"{w}x{h}" for w, h in sorted(known, key=lambda s: (s[0] * s[1], s)))
    raise ValueError(f"{model} cannot draw {width}x{height}, and DejaDrew never resizes or crops an image. The nearest "
                     f"size it can draw is {near[0][0]}x{near[0][1]}. Tell the user, and set width and height in "
                     f"config.json (the style's, or the board's or item's when it has its own) to one of its sizes: {rest}.")
