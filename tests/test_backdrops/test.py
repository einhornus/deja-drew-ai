"""Which weak_color suits the image model best? Draw new poses from cut-outs on each backdrop.

    python tests/test_backdrops/test.py references    the style reference and three subjects, cut out
    python tests/test_backdrops/test.py scenes        every backdrop x subject x seed, on both models
    python tests/test_backdrops/test.py open          the same without asking for any background

Costs OpenRouter credit: about $0.40 for the references, $4.30 for the scenes, $1.40 for
open. A run stops before
BUDGET, and images already drawn are not paid for again (output/<model>/.dejadrew).

The subjects have no outlines, so nothing but the backdrop shows where the white one ends. Every
request asks for a flat light blue background: whatever else is behind a subject was copied from
the backdrop of the references.

Results: output/<model>/<subject>.png, a sheet with a row per backdrop (the reference as sent,
then each seed), and output/results.json.
"""

from __future__ import annotations

import io
import json
import shutil
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from dejadrew import backdrop, draw, imagegen, project, style as styles  # noqa: E402
from dejadrew.store import Store  # noqa: E402

# --- constants ---------------------------------------------------------------
OUTPUT = HERE / "output"
BUDGET = 5.8  # credits, over all runs
DRAW_COST = 0.15  # the most one draw has cost
CHEAP = "google/gemini-nano-banana-3"
MODELS = {"nano_banana_3": CHEAP, "gemini_3_pro": "google/gemini-3-pro-image"}
BACKDROPS = {"white": "white", "checkboard": "checkboard", "light_gray": "#d0d0d0", "mid_gray": "#808080"}
SEEDS = (1, 2)
SIZE = 1024
BLUE = (168, 212, 240)

STYLE = """\
Art style: a hand-painted game sprite in opaque gouache. Soft rounded shapes built from a few flat tones with visible brush edges, and no outlines at all: shapes end where their paint ends. Gentle light from the upper left, small simple details, friendly proportions.

One subject, whole and centred, on a completely flat, even light blue background (#a8d4f0). No ground, no cast shadow, no scenery, no border."""
OPEN_STYLE = STYLE.split("One subject")[0] + "One subject, whole and centred."
# (model, backdrop, subject): both models are too dear to draw everything again.
OPEN = [("nano_banana_3", board, name) for name in ("bear", "parrot") for board in BACKDROPS]
OPEN += [("gemini_3_pro", board, "bear") for board in ("white", "checkboard")]
REFERENCE = "A closed wooden treasure chest with brass corners, seen from three quarters."
SUBJECTS = {
    "bear": ("A white polar bear cub: pure white fur all over, round ears, a small black nose and black eyes.",
             "The Bear sits and scratches its ear with a hind paw."),
    "raven": ("A black raven: glossy black feathers all over, a heavy black beak, dark gray legs and a small amber eye.",
              "The Raven spreads both wings, about to take off."),
    "parrot": ("A parrot: a red head and chest, a yellow band across the wings, blue wing tips and tail, a white face patch and a gray beak.",
               "The Parrot hangs upside down from a short branch by one foot."),
}

_spent = threading.Lock()


def spend() -> float:
    """What every run so far has cost, all stores together."""
    total = 0.0
    for file in OUTPUT.rglob("cache.sqlite"):
        with Store(file.parents[1]) as db:
            total += db.spend()["cost"]
    return total + sum(json.loads(f.read_text())["cost"] for f in OUTPUT.glob("*_raw.json"))


def references() -> None:
    """The style reference, then the subjects, each drawn by the cheap model and cut out."""
    OUTPUT.mkdir(exist_ok=True)
    raw = OUTPUT / "reference_raw.png"
    if not raw.is_file():
        data, cost = imagegen.generate(CHEAP, [f"{STYLE}\n\n# Subject to draw\n{REFERENCE}"], "1:1", 1)
        raw.write_bytes(data)
        (OUTPUT / "reference_raw.json").write_text(json.dumps({"cost": cost or DRAW_COST}))
    root = make_project("nano_banana_3")
    with ThreadPoolExecutor(3) as pool:
        for result, _ in pool.map(lambda name: draw.draw(root, f"elements/{name}", 1), SUBJECTS):
            print(result["target"], result["status"], result.get("cost"))


def make_project(model: str, kind: str = "") -> Path:
    """The project of `model`: a board per backdrop, a scene per subject. Scenes keep their background."""
    root, style = OUTPUT / (kind + model), OUTPUT / f"{kind}{model}_style"
    if not (root / "style").is_dir():
        styles.write(style, OPEN_STYLE if kind else STYLE, SIZE, SIZE, MODELS[model], None, OUTPUT / "reference_raw.png", bg_removal=True)
        project.create(root, style)
    for name, (looks, scene) in SUBJECTS.items():
        project.add_element(root, name, "character", looks)
        for board, colour in BACKDROPS.items():
            project.add_board(root, board, bg_removal=False, weak_color=colour)
            if (root / "elements" / name).is_dir():
                project.add_scene(root, board, name, scene, [name])
    return root


def scenes() -> None:
    draw_all("", [(model, board, name) for name in SUBJECTS for board in BACKDROPS for model in MODELS])


def open_background() -> None:
    draw_all("open_", OPEN)


def draw_all(kind: str, jobs: list) -> None:
    roots = {model: make_project(model, kind) for model in MODELS}
    for root in roots.values():  # all work from the same references
        for file in ("style/reference.png", *(f"elements/{name}/image.png" for name in SUBJECTS)):
            if (source := OUTPUT / "nano_banana_3" / file) != root / file:
                shutil.copyfile(source, root / file)
    reserved = [0]

    def run(job) -> list[dict]:
        model, board, name = job
        rows = []
        for seed in SEEDS:
            target = roots[model] / "images" / f"{name}_{board}_{seed}.png"
            row = {"model": model, "backdrop": board, "subject": name, "seed": seed}
            if target.is_file():
                with Image.open(target) as img:
                    rows.append({**row, **leak(img.convert("RGB"))})
                continue
            with _spent:
                if spend() + DRAW_COST * (reserved[0] + 1) > BUDGET:
                    print("budget reached, not drawn:", *job, seed)
                    continue
                reserved[0] += 1
            try:
                result, png = draw.draw(roots[model], f"boards/{board}/{name}", seed)
            except imagegen.ImageGenError as exc:
                print("FAILED", *job, seed, exc)
                continue
            finally:
                with _spent:
                    reserved[0] -= 1
            if png is None:
                print("blocked", *job, seed)
                continue
            img = Image.open(io.BytesIO(png)).convert("RGB")
            target.parent.mkdir(exist_ok=True)
            img.save(target)
            rows.append({**row, **leak(img)})
        return rows

    # Close to the budget, one at a time: each draw under way reserves DRAW_COST.
    with ThreadPoolExecutor(8 if spend() + 8 * DRAW_COST < BUDGET else 1) as pool:
        rows = [row for found in pool.map(run, jobs) for row in found]
    (OUTPUT / f"{kind}results.json").write_text(json.dumps(rows, indent=2))
    for model, name in sorted({(model, name) for model, _, name in jobs}):
        sheet(kind + model, name)
    for model in MODELS:
        for board in BACKDROPS:
            some = [r for r in rows if (r["model"], r["backdrop"]) == (model, board)]
            if some:
                print(f"{model:14} {board:11} n {len(some)}  off blue {[round(r['off_blue']) for r in some]}  "
                      f"uneven {[round(r['uneven'], 1) for r in some]}")


def leak(img: Image.Image) -> dict:
    """How far the border of `img` is from the blue asked for (mean RGB distance), and how uneven it is."""
    rgb, edge = np.asarray(img).astype(float), 24
    border = np.concatenate([rgb[:edge].reshape(-1, 3), rgb[-edge:].reshape(-1, 3),
                             rgb[:, :edge].reshape(-1, 3), rgb[:, -edge:].reshape(-1, 3)])
    return {"off_blue": float(np.linalg.norm(np.median(border, axis=0) - BLUE)), "uneven": float(border.std(axis=0).mean())}


def sheet(model: str, name: str) -> None:
    cell = 380
    out = Image.new("RGB", ((cell + 8) * (1 + len(SEEDS)), (cell + 8) * len(BACKDROPS)))
    with Image.open(OUTPUT / model / "elements" / name / "image.png") as element:
        for y, (board, colour) in enumerate(BACKDROPS.items()):
            shown = [backdrop.flatten(element, colour)]
            shown += [Image.open(f) if (f := OUTPUT / model / "images" / f"{name}_{board}_{seed}.png").is_file()
                      else Image.new("RGB", (cell, cell)) for seed in SEEDS]
            for x, img in enumerate(shown):
                out.paste(img.resize((cell, cell), Image.LANCZOS), (x * (cell + 8), y * (cell + 8)))
    out.save(OUTPUT / model / f"{name}.png")


if __name__ == "__main__":
    {"references": references, "scenes": scenes, "open": open_background}[sys.argv[1]]()
    print(f"spent so far: {spend():.2f} credits")
