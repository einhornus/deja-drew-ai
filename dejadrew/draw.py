"""Draw or edit one item, through the cache, then save its normalized PNG.

The cache keeps the raw model bytes. Every image.png is made from them in this order: its
background is removed (when config.json asks for it), then it is
normalized to the look measured from reference.png (when config.json asks for it). PNG text
chunks record `input_hash`, `seed`, `normalized` and `bg_removed`, so no step runs twice.
Nothing is ever enlarged, shrunk or cropped: an image has the size the model drew.
An image with a transparent background is returned as an opaque picture (`backdrop.sheet`).
"""

from __future__ import annotations

import io
import re
from pathlib import Path

from PIL import Image, ImageOps
from PIL.PngImagePlugin import PngInfo

from . import backdrop, background, imagegen, normalize, project, quality, request
from . import style as styles
from .store import Store


def draw(project_path: str | Path, target: str, seed: int, instruction: str | None = None) -> tuple[dict, bytes | None]:
    """Draw `target` at `seed`, or edit its current image when `instruction` is given.

    Returns the tool result and the PNG to show the agent (None when the model refused).
    """
    root = project.root(project_path)
    it = project.item(root, target)
    style = project.styled(root, styles.load(root / "style"), it.dir)
    if it.kind == "scene" and (root / "key_art" / "prompt.md").is_file() and not (root / "key_art" / "image.png").is_file():
        raise ValueError("This project has key art that is not drawn yet. Run draw_key_art first.")
    req = request.build(root, style, it, instruction)
    kind = "edit" if instruction is not None else "draw"
    _ready(style)
    with Store(root) as db:
        key = _repeated_edit(db, req, seed, it.target, instruction) or req.cache_key(seed)
        result = _generate(db, req, seed, it.target, kind, it.prompt(), instruction, key)
        if result["status"] == "blocked":
            return result, None
        raw = result.pop("raw")
        png, extra, view = save(db, raw, it.image, style, {"input_hash": req.input_hash, "seed": str(seed)})
        attempt = db.open_round(it.target) + 1
    limit = style.attempt_limit(it.kind)
    result.update(
        target=it.target,
        path=str(it.image),
        cost=_total(result["cost"], extra),
        seed=seed,
        attempt=attempt,
        attempt_limit=limit,
        **view,
        qc=quality.brief(root, style, it),
    )
    return result, png


def restore(project_path: str | Path, target: str, draw_id: int) -> tuple[dict, bytes]:
    """Make an earlier draw or edit of `target` its image.png again, from the stored model bytes.

    Never calls the image model; a background it has not removed from this image before is billed. The image keeps the input hash it was drawn from, so it shows as
    stale when the item's inputs have changed since.
    """
    root = project.root(project_path)
    it = project.item(root, target)
    style = project.styled(root, styles.load(root / "style"), it.dir)
    with Store(root) as db:
        row = db.draw(it.target, draw_id)
        raw = db.image(row["key"]) if row else None
        if raw is None:
            raise ValueError(f"{it.target} has no stored draw {draw_id}. get_history lists its draws.")
        png, cost, view = save(db, raw, it.image, style, {"input_hash": row["input_hash"], "seed": str(row["seed"])})
        new = db.log_draw(it.target, "restore", row["seed"], row["key"], row["input_hash"], row["prompt"],
                          row["instruction"], 0.0, True, "ok")
    result = {"status": "ok", "target": it.target, "path": str(it.image), "seed": row["seed"], "draw": new, "cost": cost,
              **view}
    if it.prompt() != row["prompt"]:
        result["note"] = ("This image was drawn from another prompt, so the item shows as stale. To keep the image, "
                          "set the prompt get_history shows for that draw.")
    return result, png


def sample(style_path: str | Path, subject: str, seed: int) -> tuple[dict, bytes | None]:
    """A test subject drawn in the style into `<style>/samples/`."""
    style = styles.load(style_path)
    req = request.sample(style, subject)
    name = re.sub(r"[^a-z0-9]+", "_", subject.lower()).strip("_")[:40] or "sample"
    path = style.path / "samples" / f"{name}_{seed}.png"
    _ready(style)
    with Store(style.path) as db:
        result = _generate(db, req, seed, f"samples/{name}", "sample", subject, None, req.cache_key(seed))
        if result["status"] == "blocked":
            return result, None
        png, extra, view = save(db, result.pop("raw"), path, style, {"input_hash": req.input_hash, "seed": str(seed)})
    result.update(path=str(path), cost=_total(result["cost"], extra), seed=seed, **view)
    return result, png


def _repeated_edit(db: Store, req: request.Request, seed: int, target: str, instruction: str | None) -> str | None:
    """The cache key of the last draw of `target` when this call asks for that same edit again.

    A client that gave up on an edit repeats it, but by then image.png may already hold the
    result: as a new request it would edit the edited image, and pay for it.
    """
    last = db.last_draw(target) if instruction is not None else None
    same = last is not None and (last["kind"], last["status"], last["seed"], last["instruction"], last["input_hash"]) == (
        "edit", "ok", seed, instruction, req.input_hash)
    return last["key"] if same else None


def _generate(db: Store, req: request.Request, seed: int, target: str, kind: str, prompt: str, instruction,
              key: str) -> dict:
    """Return the raw image for `req` at `seed`, from the cache (under `key`) or the model, and log the draw.

    The result is `{"status": "ok", "draw", "cached", "cost", "raw"}`, or
    `{"status": "blocked", ...}` when the model refused the prompt.

    A client may give up on a slow draw and call again while the first call is still
    running: the second one waits for the first and takes its image from the cache.
    """
    raw = db.image(key)
    cached = raw is not None
    cost: float | None = 0.0
    if raw is None:
        with db.drawing(key):
            raw = db.image(key)
            cached = raw is not None
            if raw is None:
                try:
                    raw, cost = imagegen.generate(req.model, req.parts, req.native.aspect_ratio, seed, req.quality,
                                                   req.weak_color, req.native.tier)
                except imagegen.ImageGenError as exc:
                    if not exc.blocked:
                        raise
                    db.log_draw(target, kind, seed, key, req.input_hash, prompt, instruction, None, False, "blocked",
                                str(exc))
                    return {"status": "blocked", "message": str(exc), "target": target, "seed": seed}
                db.put_image(key, raw)
    row = db.log_draw(target, kind, seed, key, req.input_hash, prompt, instruction, cost, cached, "ok")
    return {"status": "ok", "draw": row, "cached": cached, "cost": cost, "raw": raw}


def _total(*costs: float | None) -> float | None:
    """The sum of `costs`, or None when OpenRouter did not report one of them."""
    return None if None in costs else round(sum(costs), 6)


def save(db: Store, raw: bytes, path: Path, style: styles.Style, tags: dict) -> tuple[bytes, float | None, dict[str, str]]:
    """Post-process, tag and write `path`, at the size the model drew.

    Returns the PNG to show the agent, the cost of the background removal, and what to add to the
    result: `view`, which explains that PNG, when it is not simply the saved file, and `size_note` when
    the image is not of the size `style` asks for.

    When the removal fails, nothing is written, but the drawing is in the cache: the same call again only
    pays for the removal.
    """
    img, done, cost = _post(db, imagegen.decode(raw), style)
    data = _write(img, path, {**tags, **done})
    notes = {}
    if img.size != (style.width, style.height):
        notes["size_note"] = (f"This image is {img.width}x{img.height}, not the {style.width}x{style.height} of config.json: "
                              "it is kept as the model drew it, never resized. Tell the user.")
    if img.mode != "RGBA":
        return data, cost, notes
    sheet, note = backdrop.sheet(img, style.weak_color, style.strong_color)
    return _png(sheet), cost, {**notes, "view": note}


def view(project_path: str | Path, image_path: str | Path) -> tuple[dict, bytes]:
    """The picture to judge an image file from: two panels (`backdrop.sheet`) when it is transparent, else itself.

    The colours are those of the item whose folder holds the image, else the style's. Writes nothing.
    """
    root = project.root(project_path)
    path = Path(image_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"No image at {path}")
    style = project.styled(root, styles.load(root / "style"), path.parent)
    result = {"status": "ok", "path": str(path), "transparent": backdrop.see_through(path)}
    if not result["transparent"]:
        return result, _png(imagegen.decode(path.read_bytes()))
    with Image.open(path) as img:
        sheet, note = backdrop.sheet(ImageOps.exif_transpose(img), style.weak_color, style.strong_color)
    return {**result, "view": note}, _png(sheet)


def normalize_file(project_path: str | Path, image_path: str | Path) -> dict:
    """Post-process an image the server did not draw, in place, as the config.json settings ask.

    An image in the folder of a scene, an element or the key art gets the settings of that item,
    any other image those of the style. The size is left alone.
    """
    root = project.root(project_path)
    path = Path(image_path).expanduser().resolve()
    style = project.styled(root, styles.load(root / "style"), path.parent)
    if not path.is_file():
        raise FileNotFoundError(f"No image at {path}")
    tags = project.read_tags(path)
    if not style.normalization and not style.bg_removal:
        return {"status": "ok", "path": str(path), "normalized": False, "bg_removed": False,
                "message": "normalization and bg_removal are both off for this image in config.json"}
    todo = {"normalized": style.normalization and tags.get("normalized") != "1",
            "bg_removed": style.bg_removal and tags.get("bg_removed") != "1"}
    if not any(todo.values()):
        return {"status": "ok", "path": str(path), **todo, "message": "already done"}
    with Image.open(path) as file:
        cut = style.bg_removal and (tags.get("bg_removed") == "1" or normalize.is_cut_out(file))
        img = ImageOps.exif_transpose(file).convert("RGBA") if cut else imagegen.decode(path.read_bytes())
    with Store(root) as db:
        img, done, cost = _post(db, img, style, normalized=not todo["normalized"])
    out = path if path.suffix.lower() == ".png" else path.with_suffix(".png")
    _write(img, out, {**tags, **done, "normalized": "1" if todo["normalized"] else tags.get("normalized", "0")})
    return {"status": "ok", "path": str(out), **todo, "cost": cost}


def _ready(style: styles.Style) -> None:
    """Fail on what would stop the post-processing of a new image, before the model is paid for it."""
    _look(style)
    if style.bg_removal:
        background.check_size(style.width, style.height)


def _look(style: styles.Style) -> normalize.DrawingStyle | None:
    """The look to normalize to, measured from the style's reference.png now; None when normalization is off."""
    if not style.normalization:
        return None
    try:
        return normalize.measure(style.reference)
    except ValueError as exc:
        raise ValueError(f"{exc}. Use another reference image, or set normalization to false in "
                         "config.json") from exc


def _post(db: Store, img: Image.Image, style: styles.Style,
          normalized: bool = False) -> tuple[Image.Image, dict[str, str], float | None]:
    """Remove the background, then normalize, each as config.json asks. The size never changes.

    An RGBA `img` is a cut-out already, so its background is not removed again. An image already
    `normalized` is not normalized again. Returns the image, the PNG tags that say which steps ran, and the cost of the removal.
    """
    look = None if normalized else _look(style)
    cost: float | None = 0.0
    if style.bg_removal and img.mode != "RGBA":
        try:
            img, cost = background.remove(img, db)
        except imagegen.ImageGenError as exc:
            raise imagegen.ImageGenError(f"The background could not be removed, so no image was written: {exc}. A drawing "
                                         "already paid for is kept: the same call again only repeats the removal.") from exc
    if look is not None:
        img = normalize.apply_image(img, look, monochrome=style.monochrome)
    if img.mode == "RGBA":
        img = background.whiten(img)
    done = {"normalized": "1" if look is not None else "0", "bg_removed": "1" if style.bg_removal else "0"}
    return img, done, cost


def _png(img: Image.Image, info: PngInfo | None = None) -> bytes:
    """`img` as PNG bytes, with `info` as text chunks."""
    buffer = io.BytesIO()
    img.save(buffer, "PNG", pnginfo=info)
    return buffer.getvalue()


def _write(img: Image.Image, path: Path, tags: dict) -> bytes:
    """Encode `img` as PNG with `tags` as text chunks and write it to `path` atomically."""
    info = PngInfo()
    for key, value in tags.items():
        info.add_text(key, str(value))
    data = _png(img, info)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)
    return data
