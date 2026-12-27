"""Normalize ten near-style images per ready-made style and show the results.

data/<style>/ holds the inputs: real works close to the style but not in it
(data/SOURCES.md). Each result goes to output/<style>/<name>.png, and
output/<style>/comparison.png shows every input next to its normalized result.

The target look is measured from the style's reference.png, as in a real draw. For a style
with normalization disabled, the sheet shows what enabling it would do.

Runs offline, one process per CPU core up to WORKERS. Pass style names to run only those.
"""

from __future__ import annotations

import os
import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))

from dejadrew import imagegen, normalize  # noqa: E402
from dejadrew import style as styles  # noqa: E402

# --- constants ---------------------------------------------------------------
DATA_DIR = HERE / "data"
OUTPUT_DIR = HERE / "output"
EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp")
IMAGES_PER_STYLE = 10
WORKERS = 6
CELL = 420          # px box each image is fitted into in comparison.png
LABEL_HEIGHT = 26
PAIRS_PER_ROW = 2


def settings(folder: Path) -> tuple[normalize.DrawingStyle, bool, bool]:
    """(measured look, monochrome, enabled) for a style folder."""
    style = styles.load(folder)
    return normalize.measure(style.reference), style.monochrome, style.normalization


def run(job: tuple[Path, Path, normalize.DrawingStyle, bool]) -> dict:
    """Normalize one image, save it, and measure its strokes before and after."""
    path, target, drawing, monochrome = job
    source = imagegen.decode(path.read_bytes())
    start = time.perf_counter()
    result = normalize.apply_image(source, drawing, monochrome=monochrome)
    seconds = time.perf_counter() - start
    result.save(target)
    before, after = (np.asarray(img, dtype=np.float32) for img in (source, result))
    return {
        "size": source.size,
        "same_size": result.size == source.size,
        "change": float(np.abs(after - before).mean()),
        "stroke_before": _stroke(path),
        "stroke_after": _stroke(target),
        "seconds": seconds,
    }


def _stroke(path: Path) -> float | None:
    """Stroke width in px at ref_width, or None when the image has too few strokes."""
    try:
        return normalize.measure(path).stroke_width
    except ValueError:
        return None


def comparison(pairs: list[tuple[str, Path, Path]]) -> Image.Image:
    """A grid of labelled pairs: the input on the left, the normalized result on the right."""
    font = ImageFont.load_default(16)
    pair_width, pair_height = CELL * 2 + 30, CELL + LABEL_HEIGHT + 14
    rows = -(-len(pairs) // PAIRS_PER_ROW)
    sheet = Image.new("RGB", (pair_width * PAIRS_PER_ROW, pair_height * rows), (128, 128, 128))
    draw = ImageDraw.Draw(sheet)
    for i, (name, source, result) in enumerate(pairs):
        x, y = i % PAIRS_PER_ROW * pair_width + 10, i // PAIRS_PER_ROW * pair_height + 4
        draw.text((x, y), f"{name}: input | normalized", font=font, fill="white")
        for column, path in enumerate((source, result)):
            img = imagegen.decode(path.read_bytes())
            img.thumbnail((CELL, CELL), Image.LANCZOS)
            sheet.paste(img, (x + column * (CELL + 6), y + LABEL_HEIGHT))
    return sheet


def main() -> None:
    bundled = styles.bundled()
    names = sys.argv[1:] or list(bundled)
    unknown = [n for n in names if n not in bundled]
    if unknown:
        raise SystemExit(f"Unknown styles: {', '.join(unknown)} (have {', '.join(bundled)})")

    failures: list[str] = []
    plans = []
    for name in names:
        folder = DATA_DIR / name
        files = sorted(p for p in folder.iterdir() if p.suffix.lower() in EXTENSIONS) if folder.is_dir() else []
        if len(files) != IMAGES_PER_STYLE:
            failures.append(f"{name}: {len(files)} images in {folder}, expected {IMAGES_PER_STYLE}")
        output = OUTPUT_DIR / name
        shutil.rmtree(output, ignore_errors=True)
        output.mkdir(parents=True)
        drawing, monochrome, enabled = settings(bundled[name])
        plans.append((name, files, output, drawing, monochrome, enabled))

    with ProcessPoolExecutor(min(WORKERS, os.cpu_count() or 1)) as pool:
        pending = [
            [pool.submit(run, (f, output / f"{f.stem}.png", drawing, monochrome)) for f in files]
            for _, files, output, drawing, monochrome, _ in plans
        ]
        for (name, files, output, drawing, _, enabled), futures in zip(plans, pending):
            origin = "enabled" if enabled else "DISABLED in the style"
            print(f"\n{name}  ({origin}; target stroke {drawing.stroke_width:.2f} px)")
            for path, future in zip(files, futures):
                r = future.result()
                strokes = " -> ".join("  - " if w is None else f"{w:4.2f}"
                                      for w in (r["stroke_before"], r["stroke_after"]))
                note = "  unchanged" if r["change"] < 0.01 else ""
                print(f"  {path.stem:40s} {r['size'][0]:4d}x{r['size'][1]:<4d}  stroke {strokes}"
                      f"  mean change {r['change']:5.1f}/255  {r['seconds']:5.2f}s{note}")
                if not r["same_size"]:
                    failures.append(f"{name}/{path.name}: the size changed")
            if files:
                comparison([(f.stem, f, output / f"{f.stem}.png") for f in files]).save(output / "comparison.png")

    print(f"\nResults in {OUTPUT_DIR}")
    if failures:
        raise SystemExit("FAILED\n  " + "\n  ".join(failures))


if __name__ == "__main__":
    main()
