"""Draw or edit one item, through the cache, then save its normalized PNG.

The cache keeps the raw model bytes. Every image.png is cropped to its
size, normalized when the style enables it, made transparent when the
style asks for it, and tagged with PNG text chunks: `input_hash`, `seed`
and `normalized=1`, so an image is never normalized twice.
"""

from __future__ import annotations

import io
import re
from pathlib import Path

from PIL import Image, ImageOps
from PIL.PngImagePlugin import PngInfo

from . import imagegen, normalize, project, quality, request
from . import style as styles
from .store import Store


def draw(project_path: str | Path, target: str, seed: int, instruction: str | None = None) -> tuple[dict, bytes | None]:
    """Draw `target` at `seed`, or edit its current image when `instruction` is given.

    Returns the tool result and the PNG bytes (None when the model refused).
    """
    root = project.root(project_path)
    style = styles.load(root / "style")
    it = project.item(root, target)
    if it.kind == "scene" and (root / "key_art" / "prompt.md").is_file() and not (root / "key_art" / "image.png").is_file():
        raise ValueError("This project has key art that is not drawn yet. Run draw_key_art first.")
    req = request.build(root, style, it, instruction)
    kind = "edit" if instruction is not None else "draw"
    with Store(root) as db:
        key = _repeated_edit(db, req, seed, it.target, instruction) or req.cache_key(seed)
        result = _generate(db, req, seed, it.target, kind, it.prompt(), instruction, key)
        if result["status"] == "blocked":
            return result, None
        raw = result.pop("raw")
        png = save(raw, it.image, req.size, style, {"input_hash": req.input_hash, "seed": str(seed)})
        attempt = db.open_round(it.target) + 1
    limit = style.attempt_limit(it.kind)
    result.update(
        target=it.target,
        path=str(it.image),
        seed=seed,
        attempt=attempt,
        attempt_limit=limit,
        qc=quality.brief(root, style, it),
    )
    return result, png


def restore(project_path: str | Path, target: str, draw_id: int) -> tuple[dict, bytes]:
    """Make an earlier draw or edit of `target` its image.png again, from the stored model bytes.

    Never calls the model. The image keeps the input hash it was drawn from, so it shows as
    stale when the item's inputs have changed since.
    """
    root = project.root(project_path)
    style = styles.load(root / "style")
    it = project.item(root, target)
    with Store(root) as db:
        row = db.draw(it.target, draw_id)
        raw = db.image(row["key"]) if row else None
        if raw is None:
            raise ValueError(f"{it.target} has no stored draw {draw_id}. get_history lists its draws.")
        png = save(raw, it.image, project.size(root, style, it), style,
                   {"input_hash": row["input_hash"], "seed": str(row["seed"])})
        new = db.log_draw(it.target, "restore", row["seed"], row["key"], row["input_hash"], row["prompt"],
                          row["instruction"], 0.0, True, "ok")
    result = {"status": "ok", "target": it.target, "path": str(it.image), "seed": row["seed"], "draw": new, "cost": 0.0}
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
    with Store(style.path) as db:
        result = _generate(db, req, seed, f"samples/{name}", "sample", subject, None, req.cache_key(seed))
        if result["status"] == "blocked":
            return result, None
        png = save(result.pop("raw"), path, req.size, style, {"input_hash": req.input_hash, "seed": str(seed)})
    result.update(path=str(path), seed=seed)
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
                    raw, cost = imagegen.generate(req.model, req.parts, req.aspect_ratio, seed, req.quality)
                except imagegen.ImageGenError as exc:
                    if not exc.blocked:
                        raise
                    db.log_draw(target, kind, seed, key, req.input_hash, prompt, instruction, None, False, "blocked",
                                str(exc))
                    return {"status": "blocked", "message": str(exc), "target": target, "seed": seed}
                db.put_image(key, raw)
    row = db.log_draw(target, kind, seed, key, req.input_hash, prompt, instruction, cost, cached, "ok")
    return {"status": "ok", "draw": row, "cached": cached, "cost": cost, "raw": raw}


def save(raw: bytes, path: Path, size: tuple[int, int], style: styles.Style, tags: dict) -> bytes:
    """Crop to `size`, post-process, tag and write `path`. Returns the PNG bytes."""
    img = ImageOps.fit(imagegen.decode(raw), size, Image.LANCZOS, centering=(0.5, 0.5))
    img, done = _post(img, style)
    return _write(img, path, {**tags, "normalized": "1" if done else "0"})


def normalize_file(project_path: str | Path, image_path: str | Path) -> dict:
    """Normalize an image the server did not draw, in place, with the project style."""
    root = project.root(project_path)
    style = styles.load(root / "style")
    path = Path(image_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"No image at {path}")
    tags = project.read_tags(path)
    if tags.get("normalized") == "1":
        return {"status": "ok", "path": str(path), "normalized": False, "message": "already normalized"}
    if style.drawing is None and not style.transparent:
        return {"status": "ok", "path": str(path), "normalized": False,
                "message": "normalization is disabled in style/normalization.json"}
    img, _ = _post(imagegen.decode(path.read_bytes()), style)
    out = path if path.suffix.lower() == ".png" else path.with_suffix(".png")
    _write(img, out, {**tags, "normalized": "1"})
    return {"status": "ok", "path": str(out), "normalized": True}


def _post(img: Image.Image, style: styles.Style) -> tuple[Image.Image, bool]:
    """Normalize and/or make transparent as the style asks. Returns the image and whether anything ran."""
    done = False
    if style.drawing is not None:
        img = normalize.apply_image(img, style.drawing, monochrome=style.monochrome)
        done = True
    if style.transparent:
        img = normalize.make_transparent(img)
        done = True
    return img, done


def _write(img: Image.Image, path: Path, tags: dict) -> bytes:
    """Encode `img` as PNG with `tags` as text chunks and write it to `path` atomically."""
    info = PngInfo()
    for key, value in tags.items():
        info.add_text(key, str(value))
    buffer = io.BytesIO()
    img.save(buffer, "PNG", pnginfo=info)
    data = buffer.getvalue()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)
    return data
