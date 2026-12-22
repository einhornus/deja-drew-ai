"""Normalize every image in data/ with the monochrome_sketch style settings.

Each result goes to output/<name>.png, and output/comparison.png shows every
input (left) next to its normalized result (right). Runs offline.
"""

from __future__ import annotations

import shutil
import sys
import time
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))

from dejadrew import imagegen, normalize  # noqa: E402
from dejadrew import style as styles  # noqa: E402

# --- constants ---------------------------------------------------------------
STYLE_DIR = REPO / "dejadrew" / "styles" / "monochrome_sketch"
DATA_DIR = HERE / "data"
OUTPUT_DIR = HERE / "output"
EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp")
COMPARISON_HEIGHT = 360  # px height of each row in comparison.png


def main() -> None:
    style = styles.load(STYLE_DIR)
    if style.drawing is None:
        raise SystemExit(f"Normalization is disabled in {STYLE_DIR / 'normalization.json'}")

    shutil.rmtree(OUTPUT_DIR, ignore_errors=True)
    OUTPUT_DIR.mkdir(parents=True)

    files = sorted(p for p in DATA_DIR.iterdir() if p.suffix.lower() in EXTENSIONS)
    if not files:
        raise SystemExit(f"No images in {DATA_DIR}")

    pairs = []
    for path in files:
        source = imagegen.decode(path.read_bytes())
        start = time.perf_counter()
        result = normalize.apply_image(source, style.drawing, monochrome=style.monochrome)
        seconds = time.perf_counter() - start
        result.save(OUTPUT_DIR / f"{path.stem}.png")
        pairs.append((source, result))
        print(f"{path.name:36s} {source.size[0]}x{source.size[1]}  {seconds:5.2f}s")

    _comparison(pairs).save(OUTPUT_DIR / "comparison.png")
    print(f"\n{len(files)} images normalized into {OUTPUT_DIR}")


def _comparison(pairs: list[tuple[Image.Image, Image.Image]]) -> Image.Image:
    """One row per image: the input, then the normalized result, at a common height."""
    rows = []
    for source, result in pairs:
        width = round(source.width * COMPARISON_HEIGHT / source.height)
        row = Image.new("RGB", (width * 2 + 10, COMPARISON_HEIGHT), (200, 0, 0))
        row.paste(source.resize((width, COMPARISON_HEIGHT), Image.LANCZOS), (0, 0))
        row.paste(result.resize((width, COMPARISON_HEIGHT), Image.LANCZOS), (width + 10, 0))
        rows.append(row)
    sheet = Image.new("RGB", (max(r.width for r in rows), sum(r.height + 10 for r in rows)), (128, 128, 128))
    y = 0
    for row in rows:
        sheet.paste(row, (0, y))
        y += row.height + 10
    return sheet


if __name__ == "__main__":
    main()
