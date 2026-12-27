"""Normalize one picture onto a fixed drawing style.

The picture's darkness d = bg - g is split into two layers:

  * wash — broad shading and the tone under hatching (a morphological
    opening of d, slightly smoothed);
  * line — everything thinner than ~2 * wash_radius (d - wash).

Each layer is nudged toward the style on its own:

  * line width — effective stroke width (ink per unit of stroke length) is
    matched by fractional grayscale dilation/erosion of the line layer. The
    widening fades out where strokes are already dense, so hatching does
    not clog.
  * line darkness — a monotone curve maps the stroke *core* darkness
    quantiles onto the style.
  * wash — a monotone curve maps wash quantiles onto the style.

Statistics are averaged per tile, not per pixel: a large hatched forest
counts like any other region that contains strokes.

A colour picture (`monochrome=False`) is white-balanced to the paper, then
the same steps run on its luminance. Each pixel's colour is kept as a
per-channel tint of the luminance darkness, so the restyled luminance is
the same as the gray result while the hue and saturation stay. Pixels that
stroke widening darkens take their tint from the ink around them. A colour
picture on dark paper is not inverted; it is left unchanged.

A cut-out (an RGBA image, its background already removed) is restyled as it
looks on white. White is then the known paper, so nothing is estimated from
the corners or inverted. The alpha stays exactly as it was: strokes at the
silhouette are not thinned from outside, and nothing grows beyond it.

All lengths are in pixels at `ref_width` and rescale with the image width.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps
from scipy.interpolate import PchipInterpolator
from skimage.morphology import skeletonize


@dataclass(frozen=True)
class DrawingStyle:
    """Target look for normalization.

    `measure` reads `stroke_width`, `line_values` and `wash_values` from the reference
    drawing each time an image is normalized. The other fields are constants of the
    method, the same for every style. Nothing here is stored in a style folder.
    """

    # Paper.
    bg: float = 1.0
    ink_threshold: float = 0.06

    # Geometry, in px at ref_width.
    ref_width: int = 1280
    wash_radius: float = 6.0          # strokes narrower than ~2r are "line"
    tile: int = 64                    # statistics are averaged per tile

    # Line layer (darkness: 0 = paper, 1 = black).
    line_threshold: float = 0.06
    stroke_width: float = 2.6         # effective width, px at ref_width
    line_quantiles: tuple[float, ...] = (0.10, 0.25, 0.50, 0.75, 0.90)
    line_values: tuple[float, ...] = (0.25, 0.38, 0.52, 0.64, 0.74)

    # Wash layer.
    wash_threshold: float = 0.03
    wash_quantiles: tuple[float, ...] = (0.10, 0.25, 0.50, 0.75, 0.90)
    wash_values: tuple[float, ...] = (0.05, 0.09, 0.15, 0.24, 0.35)

    # Strengths and clamps. 0 leaves the picture unchanged.
    width_strength: float = 0.8
    line_strength: float = 0.8
    wash_strength: float = 0.6
    width_ratio_limits: tuple[float, float] = (0.6, 1.8)
    max_width_change: float = 1.5     # px at ref_width
    density_guard: tuple[float, float] = (0.35, 0.65)  # stroke coverage
    slope_limits: tuple[float, float] = (0.4, 2.5)
    snap: tuple[float, float] = (0.02, 0.05)


# Same weights as PIL's grayscale conversion (ITU-R 601).
_LUMA = np.array([0.299, 0.587, 0.114], dtype=np.float32)

# Corners whose channels differ by more than this are scenery, not paper.
_MAX_PAPER_TINT = 0.12

# A picture is monochrome when 99.9% of its pixels differ less than this between channels.
# Scans of pencil, ink and chalk stay under 0.19, colour works start above 0.3.
_MONOCHROME_CHROMA = 0.2
# Paper more tinted than this is a coloured ground.
_MAX_TONED_PAPER = 0.3
# An image is a cut-out when more than this share of it is fully transparent.
_MIN_CLEARED = 0.01


def is_cut_out(img: Image.Image) -> bool:
    """True when a visible part of `img` is fully transparent: its background was removed."""
    if "A" not in img.getbands() and "transparency" not in img.info:
        return False
    cleared = img.convert("RGBA").getchannel("A").histogram()[0]
    return cleared > _MIN_CLEARED * img.width * img.height


def _is_cut_out_file(path: Path) -> bool:
    with Image.open(path) as img:
        return is_cut_out(img)


def _load(path: Path, monochrome: bool = True) -> np.ndarray | None:
    """Float image in 0..1 at the file's own size: (h, w) gray, or (h, w, 3) RGB."""
    try:
        img = Image.open(path)
        img.load()
    except (OSError, ValueError):
        return None
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        flat = Image.new("RGB", img.size, (255, 255, 255))
        flat.paste(img, mask=img.getchannel("A"))
        img = flat
    elif img.mode != "L":
        img = img.convert("RGB")
    if not monochrome:
        return np.asarray(img.convert("RGB")).astype(np.float32) / np.float32(255.0)
    gray = np.asarray(ImageOps.grayscale(img))
    if gray.dtype == np.uint16:
        return gray.astype(np.float32) / np.float32(65535.0)
    return gray.astype(np.float32) / np.float32(255.0)


def _luma(rgb: np.ndarray) -> np.ndarray:
    """Luminance of an (h, w, 3) RGB array."""
    return (rgb @ _LUMA).astype(np.float32)


def estimate_background(g: np.ndarray, patch_frac: float = 0.04) -> float:
    """Paper value from the corners. One corner that contains drawing is dropped."""
    height, width = g.shape
    patch = max(4, int(min(height, width) * patch_frac))
    patch = min(patch, height, width)
    corners = (
        g[:patch, :patch],
        g[:patch, -patch:],
        g[-patch:, :patch],
        g[-patch:, -patch:],
    )
    medians = np.array([np.median(corner) for corner in corners], dtype=np.float64)
    spreads = np.array(
        [np.percentile(corner, 90) - np.percentile(corner, 10) for corner in corners],
        dtype=np.float64,
    )
    cleanest = np.argsort(spreads)[:3]
    return float(np.median(medians[cleanest]))


def normalize_background(g: np.ndarray, style: DrawingStyle) -> np.ndarray:
    """Make the paper `style.bg`, inverting a drawing on dark paper. Black stays black."""
    bg = estimate_background(g)
    if bg < 0.5:
        g = 1.0 - g
        bg = 1.0 - bg
    return np.clip(g / np.maximum(bg, 1e-3) * style.bg, 0.0, 1.0).astype(np.float32)


def normalize_background_color(rgb: np.ndarray, style: DrawingStyle) -> np.ndarray | None:
    """White-balance the paper to `style.bg`. None when the paper is dark.

    Tinted corners get one gain for all channels, so a coloured scene that
    reaches the corners keeps its hue.
    """
    bgs = np.array([estimate_background(rgb[..., c]) for c in range(3)], dtype=np.float64)
    luma_bg = float(bgs @ _LUMA)
    if luma_bg < 0.5:
        return None
    tinted = float(bgs.max() - bgs.min()) > _MAX_PAPER_TINT
    papers = [luma_bg] * 3 if tinted else [float(bg) for bg in bgs]
    out = np.stack(
        [rgb[..., c] / np.maximum(papers[c], 1e-3) * style.bg for c in range(3)], axis=-1
    )
    return np.clip(out, 0.0, 1.0).astype(np.float32)


def _strictly_increasing(values: np.ndarray, eps: float = 1e-4) -> np.ndarray:
    ordered = np.maximum.accumulate(np.asarray(values, dtype=np.float64))
    return ordered + np.arange(len(ordered)) * eps


def _knots(values, top: float) -> np.ndarray:
    """Monotone knots on [0, top], first pinned to 0 and last to `top`."""
    knots = _strictly_increasing(np.concatenate([[0.0], np.asarray(values, np.float64), [top]]))
    knots[-1] = top
    for i in range(len(knots) - 2, -1, -1):
        if knots[i] >= knots[i + 1]:
            knots[i] = knots[i + 1] - 1e-4
    return knots


def _disk(radius: int) -> np.ndarray:
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * radius + 1, 2 * radius + 1))


def _tile_ids(shape: tuple[int, int], tile: int) -> np.ndarray:
    height, width = shape
    nx = (width + tile - 1) // tile
    return (np.arange(height) // tile)[:, None] * nx + (np.arange(width) // tile)[None, :]


def _tile_weights(ids: np.ndarray, min_count: int) -> np.ndarray:
    """Per-sample weights: every tile with enough samples sums to 1."""
    counts = np.bincount(ids)[ids]
    return np.where(counts >= min_count, 1.0 / np.maximum(counts, 1), 0.0)


def _wquantile(values: np.ndarray, weights: np.ndarray, qs) -> np.ndarray | None:
    keep = weights > 0
    if not keep.any():
        return None
    v, w = values[keep], weights[keep]
    order = np.argsort(v)
    v, w = v[order], w[order]
    cdf = (np.cumsum(w) - 0.5 * w) / w.sum()
    return np.interp(np.asarray(qs, dtype=np.float64), cdf, v)


def _monotone_lut(src_q, dst_q, strength: float, slope_limits, n: int = 1024):
    """Monotone curve on [0, 1] with 0 -> 0 and 1 -> 1, slope-limited."""
    curve = PchipInterpolator(_knots(src_q, 1.0), _knots(dst_q, 1.0))
    grid = np.linspace(0.0, 1.0, n)
    lut = curve(grid)
    dx = 1.0 / (n - 1)
    lo, hi = slope_limits
    slopes = np.clip(np.diff(lut), lo * dx, hi * dx)
    rebuilt = np.concatenate([[0.0], np.cumsum(slopes)])
    lut = rebuilt / rebuilt[-1]
    return grid, (1.0 - strength) * grid + strength * lut


# --- Layers -----------------------------------------------------------------

def split_layers(g: np.ndarray, style: DrawingStyle, scale: float) -> tuple[np.ndarray, np.ndarray]:
    """Darkness split into (wash, line), with wash + line == bg - g."""
    d = np.clip(style.bg - g, 0.0, 1.0).astype(np.float32)
    r = max(1, int(round(style.wash_radius * scale)))
    wash = cv2.morphologyEx(d, cv2.MORPH_OPEN, _disk(r))
    wash = cv2.GaussianBlur(wash, (0, 0), r / 2.0)
    wash = np.minimum(wash, d)
    return wash, d - wash


@dataclass
class LineStats:
    """Measured line layer: effective stroke width, core darkness quantiles, local coverage."""

    width_px: float          # effective stroke width in image px
    core_q: np.ndarray       # core darkness at style.line_quantiles
    coverage: np.ndarray     # local stroke coverage, 0..1


def line_stats(line: np.ndarray, style: DrawingStyle, scale: float) -> LineStats | None:
    # Half-maximum stroke mask, so width does not depend on darkness.
    """Stroke width and core darkness of the line layer, or None when it has too few strokes."""
    peak = cv2.dilate(line, _disk(max(1, int(round(2.0 * scale)))))
    stroke = (line > style.line_threshold) & (line >= 0.5 * peak)
    skel = skeletonize(stroke)
    if int(skel.sum()) < 200:
        return None

    tile = max(8, int(round(style.tile * scale)))
    ids = _tile_ids(line.shape, tile)
    n_tiles = int(ids.max()) + 1
    min_len = max(8, tile // 4)

    support = cv2.dilate(stroke.astype(np.uint8), _disk(1)).astype(bool)
    ink = np.bincount(ids[support], weights=line[support], minlength=n_tiles)
    core_sum = np.bincount(ids[skel], weights=line[skel], minlength=n_tiles)
    length = np.bincount(ids[skel], minlength=n_tiles)
    ok = length >= min_len
    if int(ok.sum()) < 4:
        return None
    # Ink per unit length / core darkness = effective width, one value per tile.
    width = float(np.median(ink[ok] / np.maximum(core_sum[ok], 1e-6)))

    core_q = _wquantile(line[skel], _tile_weights(ids[skel], min_len), style.line_quantiles)
    if core_q is None:
        return None
    coverage = cv2.GaussianBlur(
        stroke.astype(np.float32), (0, 0), max(1.0, 2.0 * style.wash_radius * scale)
    )
    return LineStats(width, core_q, coverage)


def wash_quantiles(wash: np.ndarray, style: DrawingStyle, scale: float) -> np.ndarray | None:
    """Wash darkness at style.wash_quantiles, or None when there is too little wash."""
    mask = wash > style.wash_threshold
    if not mask.any():
        return None
    tile = max(8, int(round(style.tile * scale)))
    ids = _tile_ids(wash.shape, tile)[mask]
    weights = _tile_weights(ids, max(16, tile * tile // 20))
    if weights.sum() < 3:
        return None
    return _wquantile(wash[mask], weights, style.wash_quantiles)


# --- Adjustments ------------------------------------------------------------

def change_width(line: np.ndarray, delta_px: float, guard: np.ndarray) -> np.ndarray:
    """Grow (delta > 0) or shrink strokes by `delta_px` total width, fractionally."""
    if abs(delta_px) < 0.05:
        return line
    height, width = line.shape
    ss = int(np.clip(4096 // max(height, width), 1, 4))
    r = abs(delta_px) / 2.0 * ss           # per side, supersampled px
    r0 = int(np.floor(r))
    t = r - r0
    op = cv2.dilate if delta_px > 0 else cv2.erode
    big = cv2.resize(line, (width * ss, height * ss), interpolation=cv2.INTER_LINEAR)

    def at(radius: int) -> np.ndarray:
        out = op(big, _disk(radius)) if radius > 0 else big
        return cv2.resize(out, (width, height), interpolation=cv2.INTER_AREA)

    moved = (1.0 - t) * at(r0) + t * at(r0 + 1)
    return line + (moved - line) * guard


def _smoothstep(edge0: float, edge1: float, values: np.ndarray) -> np.ndarray:
    t = np.clip((values - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def snap_to_white(img: np.ndarray, style: DrawingStyle) -> np.ndarray:
    """Near-paper pixels become paper. A colour pixel snaps on its darkest channel."""
    near, far = style.snap
    key = img if img.ndim == 2 else img.min(axis=-1)
    weight = _smoothstep(style.bg - far, style.bg - near, key)
    if img.ndim == 3:
        weight = weight[..., None]
    return img + (style.bg - img) * weight


def recolor(
    rgb: np.ndarray,
    dark_before: np.ndarray,
    dark_after: np.ndarray,
    style: DrawingStyle,
    scale: float,
) -> np.ndarray:
    """Give the restyled luminance darkness back its colour.

    Each channel's darkness is a tint times the luminance darkness. Where
    the source had ink the tint is the pixel's own; on near-paper pixels it
    is the ink-weighted tint around them, so widened strokes keep their colour.
    """
    dark_c = np.clip(style.bg - rgb, 0.0, 1.0).astype(np.float32)
    own = dark_c / np.maximum(dark_before, 1e-3)[..., None]
    sigma = max(1.0, style.wash_radius * scale)
    near_d = cv2.GaussianBlur(dark_before, (0, 0), sigma)
    near_c = cv2.GaussianBlur(dark_c, (0, 0), sigma)
    around = np.where(
        (near_d > 1e-3)[..., None], near_c / np.maximum(near_d, 1e-3)[..., None], 1.0
    )
    trust = _smoothstep(0.005, 0.03, dark_before)[..., None]
    tint = trust * own + (1.0 - trust) * around
    return np.clip(style.bg - tint * dark_after[..., None], 0.0, 1.0).astype(np.float32)


def apply_array(img: np.ndarray, style: DrawingStyle, *, monochrome: bool = True,
                alpha: np.ndarray | None = None) -> np.ndarray:
    """Restyle a (h, w) gray image, or with `monochrome=False` a (h, w, 3) RGB one.

    `alpha` (h, w) is given for a cut-out: `img` then shows it on white.
    """
    if monochrome:
        if img.ndim == 3:
            img = _luma(img)
        dark = _restyle(img if alpha is not None else normalize_background(img, style), style, alpha)
        return np.clip(snap_to_white(style.bg - dark, style), 0.0, 1.0).astype(np.float32)

    if img.ndim == 2:
        img = np.repeat(img[..., None], 3, axis=-1)
    rgb = img if alpha is not None else normalize_background_color(img, style)
    if rgb is None:  # dark paper
        return img.astype(np.float32)
    g = _luma(rgb)
    dark = _restyle(g, style, alpha)
    scale = g.shape[1] / style.ref_width
    out = recolor(rgb, np.clip(style.bg - g, 0.0, 1.0), dark, style, scale)
    return np.clip(snap_to_white(out, style), 0.0, 1.0).astype(np.float32)


def _inside(alpha: np.ndarray, style: DrawingStyle, scale: float) -> np.ndarray:
    """1 inside a cut-out, 0 on its rim, as wide as thinning can reach.

    Thinning the outline from outside would leave opaque white pixels at the silhouette:
    a halo on anything but white.
    """
    reach = int(np.ceil(style.max_width_change / 2.0 * scale)) + 1
    padded = cv2.copyMakeBorder((alpha >= 1.0).astype(np.uint8), reach, reach, reach, reach, cv2.BORDER_REPLICATE)
    return cv2.erode(padded, _disk(reach))[reach:-reach, reach:-reach].astype(np.float32)


def _restyle(g: np.ndarray, style: DrawingStyle, alpha: np.ndarray | None = None) -> np.ndarray:
    """Restyled darkness of a gray image whose paper is already `style.bg`. `alpha` as in `apply_array`."""
    scale = g.shape[1] / style.ref_width
    wash, line = split_layers(g, style, scale)

    stats = line_stats(line, style, scale)
    if stats is not None:
        src_w = stats.width_px / scale
        lo, hi = style.width_ratio_limits
        goal = src_w * float(np.clip((style.stroke_width / src_w) ** style.width_strength, lo, hi))
        goal = float(np.clip(goal, src_w - style.max_width_change, src_w + style.max_width_change))
        if goal > src_w:
            guard = 1.0 - _smoothstep(*style.density_guard, stats.coverage)
        else:
            guard = np.ones_like(line) if alpha is None else _inside(alpha, style, scale)
        line = change_width(line, (goal - src_w) * scale, guard.astype(np.float32))

        after = line_stats(line, style, scale) or stats
        grid, lut = _monotone_lut(after.core_q, style.line_values,
                                  style.line_strength, style.slope_limits)
        line = np.interp(line, grid, lut).astype(np.float32)

    wq = wash_quantiles(wash, style, scale)
    if wq is not None:
        grid, lut = _monotone_lut(wq, style.wash_values, style.wash_strength, style.slope_limits)
        wash = np.interp(wash, grid, lut).astype(np.float32)

    return np.clip(wash + line, 0.0, style.bg).astype(np.float32)


# --- Style measurement ------------------------------------------------------

def measure(path: Path) -> DrawingStyle:
    """Read stroke width, line core darkness and wash tone from one reference."""
    base = DrawingStyle()
    gray = _load(path)
    if gray is None:
        raise OSError(f"Could not read {path}")
    if not _is_cut_out_file(path):  # the paper of a cut-out is white already
        gray = normalize_background(gray, base)
    scale = gray.shape[1] / base.ref_width
    wash, line = split_layers(gray, base, scale)
    stats = line_stats(line, base, scale)
    if stats is None:
        raise ValueError(f"{path.name} has too few strokes to measure a style")
    wq = wash_quantiles(wash, base, scale)
    return replace(
        base,
        stroke_width=round(stats.width_px / scale, 3),
        line_values=tuple(round(float(v), 3) for v in stats.core_q),
        wash_values=base.wash_values if wq is None else tuple(round(float(v), 3) for v in wq),
    )


# --- In-memory helpers used by the MCP server ---------------------------------

def apply_image(img: Image.Image, style: DrawingStyle, *, monochrome: bool) -> Image.Image:
    """Restyle a PIL image and return the result as RGB, or a cut-out (RGBA) as RGBA with the same alpha."""
    if img.mode == "RGBA":
        return _apply_cut_out(img, style, monochrome)
    rgb = np.asarray(img.convert("RGB")).astype(np.float32) / np.float32(255.0)
    out = apply_array(_luma(rgb) if monochrome else rgb, style, monochrome=monochrome)
    unit = (np.clip(out, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
    return Image.fromarray(unit).convert("RGB")


def _apply_cut_out(img: Image.Image, style: DrawingStyle, monochrome: bool) -> Image.Image:
    """Restyle a cut-out as it looks on white, then take the white out of its soft edges again."""
    rgba = np.asarray(img).astype(np.float32) / np.float32(255.0)
    alpha = rgba[..., 3]
    soft = alpha[..., None]
    out = apply_array(1.0 - soft * (1.0 - rgba[..., :3]), style, monochrome=monochrome, alpha=alpha)
    if out.ndim == 2:
        out = np.repeat(out[..., None], 3, axis=-1)
    colour = np.where(soft > 0, 1.0 - (1.0 - out) / np.maximum(soft, 1e-3), 1.0)
    result = np.empty_like(np.asarray(img))
    result[..., :3] = (np.clip(colour, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
    result[..., 3] = np.asarray(img)[..., 3]
    return Image.fromarray(result)


def is_monochrome(path: Path) -> bool:
    """True when almost no pixel carries visible colour, the tint of old or toned paper aside."""
    rgb = _load(path, monochrome=False)
    if rgb is None:
        raise OSError(f"Could not read {path}")
    if _is_cut_out_file(path):
        paper = np.ones(3, dtype=np.float32)
    else:
        paper = np.array([estimate_background(rgb[..., c]) for c in range(3)], dtype=np.float32)
    if paper.max() - paper.min() > _MAX_TONED_PAPER:
        return False
    if paper.min() > 0.2:  # not black paper
        rgb = np.clip(rgb / paper, 0.0, 1.0)
    chroma = rgb.max(axis=-1) - rgb.min(axis=-1)
    return float(np.percentile(chroma, 99.9)) < _MONOCHROME_CHROMA
