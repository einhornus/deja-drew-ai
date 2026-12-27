"""Remove the background of ten tricky images per kind of difficulty and show the results.

data/<kind>/ holds the inputs: real photos and paintings that are hard to cut out
(data/SOURCES.md). Each result goes to output/<kind>/<name>.png, and
output/<kind>/comparison.png shows every input next to its result on a checkerboard
(leftover background, holes) and on magenta (halos, half-transparent edges).

How good a cut-out is has to be judged on the sheets: only a result that is not an RGBA
image of the input's size fails the test.

Costs OpenRouter credit: about $0.01 per image, $0.40 for all. The cut-outs are kept in
output/.dejadrew, so running it again is free; delete that folder to ask the model again.
Pass kinds to run only those.
"""

from __future__ import annotations

import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))

from dejadrew import background, imagegen  # noqa: E402
from dejadrew.store import Store  # noqa: E402

# --- constants ---------------------------------------------------------------
DATA_DIR = HERE / "data"
OUTPUT_DIR = HERE / "output"
KINDS = ("fine_hair", "transparent", "holes", "low_contrast")
EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp")
IMAGES_PER_KIND = 10
WORKERS = 6
CELL = 420          # px box each image is fitted into in comparison.png
LABEL_HEIGHT = 26
ROWS_PER_COLUMN = 5
CHECKER = 14        # px side of a checkerboard square
MAGENTA = (255, 0, 255)


def run(job: tuple[Path, Path]) -> dict:
    """Remove the background of one image, save it, and measure the transparency."""
    path, target = job
    source = imagegen.decode(path.read_bytes())
    start = time.perf_counter()
    with Store(OUTPUT_DIR) as db:
        result, cost = background.remove(source, db)
    seconds = time.perf_counter() - start
    result.save(target)
    alpha = np.asarray(result.convert("RGBA"))[..., 3]
    border = np.concatenate([alpha[0], alpha[-1], alpha[1:-1, 0], alpha[1:-1, -1]])
    return {
        "size": source.size,
        "valid": result.mode == "RGBA" and result.size == source.size,
        "cleared": float((alpha == 0).mean()),
        "partial": float(((alpha > 0) & (alpha < 255)).mean()),
        "border": float((border == 0).mean()),
        "seconds": seconds,
        "cost": cost,
    }


def _checkerboard(size: tuple[int, int]) -> Image.Image:
    y, x = np.indices((size[1], size[0])) // CHECKER
    return Image.fromarray(np.where((x + y) % 2, 255, 200).astype(np.uint8)).convert("RGB")


def comparison(pairs: list[tuple[str, Path, Path]]) -> Image.Image:
    """A grid of labelled triples: the input, the cut-out on a checkerboard and on magenta."""
    font = ImageFont.load_default(16)
    width, height = CELL * 3 + 36, CELL + LABEL_HEIGHT + 14
    columns = -(-len(pairs) // ROWS_PER_COLUMN)
    sheet = Image.new("RGB", (width * columns, height * min(len(pairs), ROWS_PER_COLUMN)), (128, 128, 128))
    draw = ImageDraw.Draw(sheet)
    for i, (name, source, result) in enumerate(pairs):
        x, y = i // ROWS_PER_COLUMN * width + 10, i % ROWS_PER_COLUMN * height + 4
        draw.text((x, y), f"{name}: input | cut-out | on magenta", font=font, fill="white")
        original = imagegen.decode(source.read_bytes())
        with Image.open(result) as opened:
            cutout = opened.convert("RGBA")
        original.thumbnail((CELL, CELL), Image.LANCZOS)
        cutout.thumbnail((CELL, CELL), Image.LANCZOS)
        cells = [original]
        for backdrop in (_checkerboard(cutout.size), Image.new("RGB", cutout.size, MAGENTA)):
            backdrop.paste(cutout, mask=cutout.getchannel("A"))
            cells.append(backdrop)
        for column, img in enumerate(cells):
            sheet.paste(img, (x + column * (CELL + 6), y + LABEL_HEIGHT))
    return sheet


def main() -> None:
    names = sys.argv[1:] or list(KINDS)
    unknown = [n for n in names if n not in KINDS]
    if unknown:
        raise SystemExit(f"Unknown kinds: {', '.join(unknown)} (have {', '.join(KINDS)})")

    failures: list[str] = []
    plans = []
    for name in names:
        folder = DATA_DIR / name
        files = sorted(p for p in folder.iterdir() if p.suffix.lower() in EXTENSIONS) if folder.is_dir() else []
        if len(files) != IMAGES_PER_KIND:
            failures.append(f"{name}: {len(files)} images in {folder}, expected {IMAGES_PER_KIND}")
        output = OUTPUT_DIR / name
        shutil.rmtree(output, ignore_errors=True)
        output.mkdir(parents=True)
        plans.append((name, files, output))

    total = 0.0
    with ThreadPoolExecutor(WORKERS) as pool:
        pending = [
            [pool.submit(run, (f, output / f"{f.stem}.png")) for f in files]
            for _, files, output in plans
        ]
        for (name, files, output), futures in zip(plans, pending):
            print(f"\n{name}")
            for path, future in zip(files, futures):
                r = future.result()
                total += r["cost"] or 0.0
                note = "  nothing removed" if r["cleared"] == 0 else "  everything removed" if r["cleared"] == 1 else ""
                print(f"  {path.stem:28s} {r['size'][0]:4d}x{r['size'][1]:<4d}  cleared {r['cleared']:4.0%}"
                      f"  partial {r['partial']:4.0%}  border cleared {r['border']:4.0%}"
                      f"  {r['seconds']:5.2f}s{note}")
                if not r["valid"]:
                    failures.append(f"{name}/{path.name}: the result is not an RGBA image of the same size")
            if files:
                comparison([(f.stem, f, output / f"{f.stem}.png") for f in files]).save(output / "comparison.png")

    print(f"\nCost ${total:.2f}. Results in {OUTPUT_DIR}")
    if failures:
        raise SystemExit("FAILED\n  " + "\n  ".join(failures))


if __name__ == "__main__":
    main()
