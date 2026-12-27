"""Draw one scene three times with every supported image model, in isolation.

Only `dejadrew.imagegen.generate` is used: no project, no style folder, no
cache, no normalization. The style's prompt is copied in below as a constant,
and the request is assembled by the server's own `request._parts`, so it has
exactly the layout of a scene request. Each model of `dejadrew/sizes.py` draws
at its own default size for RATIO. Every run calls OpenRouter (needs
OPENROUTER_API_KEY, costs credit: about $2.30 per seed, see MODELS.md).

Results: output/scene_<model>_seed<N>.png (the model's image as returned; the
"/" of the model name is written "_"), and
output/request.txt with the prompt as sent, each reference image shown as
[image N: path] where it is attached.
"""

from __future__ import annotations

import io
import shutil
import sys
import time
from types import SimpleNamespace
from pathlib import Path

import httpx
from PIL import Image

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))

from dejadrew import imagegen, request, sizes  # noqa: E402

# --- constants ---------------------------------------------------------------
REFERENCES_DIR = HERE / "references"
OUTPUT_DIR = HERE / "output"
SEEDS = (1,)

MODELS = sizes.MODELS  # every supported model; shorten to compare only some
QUALITY = "medium"  # sent only to OpenAI models, which require one
RATIO = "16:9"

# Copied from dejadrew/styles/monochrome_sketch/prompt.md.
STYLE_PROMPT = """\
Art style: a delicate hand-drawn graphite pencil sketch in a traditional naturalist sketchbook style on a completely white background. Monochrome gray graphite only, no color. Pure white background, completely clean and empty, with no paper texture, no cast shadows on the paper, no vignette, and no border.

Linework: thin, light, confident pencil outlines of slightly varying weight, soft and slightly sketchy, with occasional faint loose construction strokes left visible. Lines taper at their ends. Outlines are darker on the shadow side and lighter or broken on the lit side.

Shading: soft, light graphite shading built from fine directional hatching strokes that follow the form and surface texture of each object. No cross-hatching grids. Mostly light to mid-gray tones, with bare white paper left as highlights. Darker graphite is used only as small accents. No solid black fills. Single soft light source from the upper left, so shading falls on the lower right of all forms.

Detail hierarchy: the main subject is the most detailed and most shaded element and the clear focal point. Secondary elements have moderate texture and lighter shading. Peripheral elements such as foliage, plants, and background objects are drawn as simple, clean outlines with minimal or no shading, and they become lighter and looser toward the edges of the image, partly fading into faint lines.

Rendering character: soft, rounded, gentle forms that are calm and anatomically believable, slightly charming but not cartoonish. Any eyes are small, dark, and glossy with a tiny white highlight. The darkest values are reserved for the eyes and a few small key details and edges.

Composition: clean, airy, and minimal, with generous white negative space around the drawing. No background scenery beyond what is described. The overall mood is elegant, quiet, and observational, like a page from an artist's nature sketchbook."""

# Attached images, in attach order: (title, note, file in references/).
# The key art is the style reference, as in a project whose key art is drawn:
# a children's storybook woodland glade with a rabbit, badger, squirrel,
# hedgehog and owl around a tree stump, drawn in this style.
IMAGES = [
    (*request.STYLE_REF, "key_art.png"),
    (f"Forest clearing ({request.KIND_WORDS['background']})", request.ELEMENT_NOTES["background"], "forest_clearing.png"),
    (f"Hedgehog ({request.KIND_WORDS['character']})", request.ELEMENT_NOTES["character"], "hedgehog.png"),
    (f"Fox ({request.KIND_WORDS['character']})", request.ELEMENT_NOTES["character"], "fox.png"),
]

SCENE_PROMPT = (
    "In the forest clearing, the hedgehog stands on top of the mossy log on the left and "
    "holds out a small toadstool in its front paws. The fox sits on the ground on the right, "
    "leaning its head down toward the hedgehog with curious, gentle interest. Eye-level view, "
    "both animals in full, the log in the middle ground."
)


def build_parts() -> list:
    """Text blocks and images in send order, laid out by the server's `request._parts`."""
    refs = [(title, note, REFERENCES_DIR / name) for title, note, name in IMAGES]
    style = SimpleNamespace(prompt=STYLE_PROMPT, no_text=True)
    return request._parts(style, "scene", refs, f"# Scene to draw\n{SCENE_PROMPT}")


def output_path(model: str, seed: int) -> Path:
    return OUTPUT_DIR / f"scene_{model.replace('/', '_')}_seed{seed}.png"


def main() -> None:
    images = [REFERENCES_DIR / name for _, _, name in IMAGES]
    missing = [p for p in images if not p.is_file()]
    if missing:
        raise SystemExit(f"Missing reference images: {', '.join(map(str, missing))}")
    parts = build_parts()

    shutil.rmtree(OUTPUT_DIR, ignore_errors=True)
    OUTPUT_DIR.mkdir(parents=True)
    shown = request.render(parts, lambda p: p.relative_to(HERE).as_posix())
    (OUTPUT_DIR / "request.txt").write_text(shown + "\n", encoding="utf-8")

    total = 0.0
    for model in MODELS:
        for seed in SEEDS:
            start = time.perf_counter()
            try:
                # No image_size: the model draws its default (cheapest) tier.
                raw, cost = imagegen.generate(model, parts, RATIO, seed, QUALITY)
            except (imagegen.ImageGenError, httpx.HTTPError) as exc:
                blocked = isinstance(exc, imagegen.ImageGenError) and exc.blocked
                print(f"{model} seed {seed}: {'BLOCKED' if blocked else 'FAILED'}  {exc}", flush=True)
                continue
            seconds = time.perf_counter() - start
            out = output_path(model, seed)
            img = Image.open(io.BytesIO(raw))
            img.save(out, "PNG")
            total += cost or 0.0
            print(f"{model} seed {seed}: {out.name}  {img.width}x{img.height}  cost={cost}  {seconds:.1f}s", flush=True)
    print(f"\ntotal cost: {total:.4f} credits, results in {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
