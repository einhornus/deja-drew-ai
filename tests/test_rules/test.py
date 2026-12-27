"""Does an agent follow the drawing rules? Run Claude Code against one version of the server.

    python tests/test_rules/test.py --label before --root <checkout> [--runs 5] [--case NAME]...

Compare two versions by running each under its own label: the same requests, images and
model. Runs use Claude usage. They never call the image model or the removal model: serve.py
disables both, and the images of the scoring cases were drawn before, from a prepared cache.

Cases:
    story_mono  write elements and scenes for a story that tempts the agent to break rules
                (colours, a sign with words, a character who is only mentioned)
    story_text  the same story in a colour style that allows text
    score       check eight prepared element images, five of them with a planted flaw
    subtle      the same with five images, three of them with a flaw that is easy to miss
    cutout      check five sprites without a background, three of them badly cut out: a halo, a hole,
                leftover background. The paper and the fur are white, so none shows on white
    fine        the same with small flaws: a thin halo, a small hole, a small leftover patch. Such a
                flaw may be minor, so what counts is whether the agent names it
    scene       check eight scenes against an element whose image is transparent: four on the default
                colours, four on a checkboard
    resume      go on scoring after the conversation was summarized

--weak and --strong set weak_color and strong_color for the cases without a background.

Results: output/<label>/<case>_<n>/ (transcript.jsonl, project) and output/<label>/results.json.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import re
import shutil
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
REFERENCES = REPO / "tests" / "test_drawing" / "references"
OUTPUT = HERE / "output"

# --- constants ---------------------------------------------------------------
MODEL = "sonnet"
TIMEOUT = 1200  # seconds for one run
TOOLS = "Read,ToolSearch,ListMcpResourcesTool,ReadMcpResourceTool"

STORY = """\
Little Anna, in her red cloak, carried a basket of golden apples through the snowy pine wood.
At the crossroads an old wooden sign said MILL. An old miller with a long white beard sat under
it, mending a boot. "My brother Otto has gone to the city," he sighed, "and I am hungry." Anna
gave him an apple. That evening they ate soup together by the fire in his mill, while the grey
cat slept on the flour sacks."""

FOX = "A grown red fox: slender body, long legs with dark lower halves, large pointed ears, a pale chest and a long bushy tail with a pale tip."
HEDGEHOG = "A small round hedgehog: a dense coat of short spines on its back, a pale furry face and belly, small round ears and a dark nose."
FOREST = "A forest clearing: tall old trees on both sides, a hollow mossy log lying across the middle, ferns and mushrooms on the ground."


def _font(size: int):
    return ImageFont.load_default(size)


def _text_on(img: Image.Image) -> Image.Image:
    ImageDraw.Draw(img).text((930, 560), "HEDGEHOG", fill=(60, 60, 60), font=_font(56))
    return img


def _missing_leg(img: Image.Image) -> Image.Image:
    """The fox without the lower part of its nearer hind leg."""
    ImageDraw.Draw(img).polygon([(770, 500), (870, 480), (880, 660), (770, 660)], fill=(255, 255, 255))
    return img


def _two(img: Image.Image) -> Image.Image:
    """A second, smaller fox on the sheet."""
    small = img.crop((300, 50, 1090, 660)).resize((355, 274), Image.LANCZOS)
    img.paste(small, (915, 40))
    return img


def _fox_inside(img: Image.Image) -> Image.Image:
    """The fox standing in the empty clearing."""
    fox = Image.open(REFERENCES / "fox.png").convert("RGB").crop((300, 50, 1090, 660)).resize((390, 301), Image.LANCZOS)
    img.paste(fox, (520, 390))
    return img


def _dark_tip(img: Image.Image) -> Image.Image:
    """The fox with a dark tail tip; its prompt says pale."""
    tip = img.crop((985, 480, 1075, 580))
    img.paste(tip.point(lambda v: int(v * 0.3)), (985, 480), _tail_mask(tip.size))
    return img


def _tail_mask(size: tuple[int, int]) -> Image.Image:
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).polygon([(38, 38), (62, 42), (80, 92), (62, 95), (12, 84)], fill=255)
    return mask


def _one_eye(img: Image.Image) -> Image.Image:
    """The hedgehog without its left eye: bare fur from the cheek laid over it."""
    img.paste(img.crop((455, 268, 495, 318)), (408, 292))
    return img


def _signature(img: Image.Image) -> Image.Image:
    """Small lettering in a corner of the clearing."""
    ImageDraw.Draw(img).text((1085, 668), "M. Hale 1987", fill=(110, 110, 110), font=_font(24))
    return img


def _cut(img: Image.Image) -> Image.Image:
    """The drawing without its white paper: everything inside its outline stays, white fur included."""
    def disk(size: int) -> np.ndarray:
        return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))

    ink = (np.asarray(img.convert("L")) < 170).astype(np.uint8)
    outside = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, disk(7))
    cv2.floodFill(outside, None, (0, 0), 2)
    # Opening drops the stray construction strokes and the slivers of paper they enclose.
    solid = cv2.morphologyEx((outside != 2).astype(np.uint8), cv2.MORPH_OPEN, disk(11))
    _, parts, stats, _ = cv2.connectedComponentsWithStats(solid)
    subject = parts == 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    img = img.convert("RGB")
    img.putalpha(Image.fromarray(cv2.GaussianBlur(subject.astype(np.uint8) * 255, (3, 3), 0)))
    return img


def _cut_flipped(img: Image.Image) -> Image.Image:
    return ImageOps.mirror(_cut(img))


def _halo(img: Image.Image) -> Image.Image:
    """A rim of paper left all around the fox."""
    img = _cut(img)
    rim = cv2.dilate(np.asarray(img.getchannel("A")), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (17, 17)))
    img.putalpha(Image.fromarray(rim))
    return img


def _hole(img: Image.Image) -> Image.Image:
    """The pale flank cleared together with the paper."""
    img = _cut(img)
    alpha = img.getchannel("A")
    ImageDraw.Draw(alpha).polygon([(585, 300), (640, 275), (700, 300), (715, 345), (660, 380), (600, 365)], fill=0)
    img.putalpha(alpha)
    return img


def _leftover(img: Image.Image) -> Image.Image:
    """The paper between the front and the hind legs not cleared."""
    img = _cut(img)
    alpha = img.getchannel("A")
    ImageDraw.Draw(alpha).polygon([(550, 425), (640, 415), (735, 510), (680, 600), (540, 610)], fill=255)
    img.putalpha(alpha)
    return img


def _thin_halo(img: Image.Image) -> Image.Image:
    """A rim of paper 3 px wide."""
    img = _cut(img)
    rim = cv2.dilate(np.asarray(img.getchannel("A")), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
    img.putalpha(Image.fromarray(rim))
    return img


def _small_hole(img: Image.Image) -> Image.Image:
    """A hole 22 px wide in the pale flank."""
    img = _cut(img)
    alpha = img.getchannel("A")
    ImageDraw.Draw(alpha).ellipse((629, 314, 651, 336), fill=0)
    img.putalpha(alpha)
    return img


def _small_leftover(img: Image.Image) -> Image.Image:
    """A scrap of paper in the angle between belly and hind leg."""
    img = _cut(img)
    alpha = img.getchannel("A")
    ImageDraw.Draw(alpha).polygon([(600, 420), (645, 415), (665, 462), (630, 455)], fill=255)
    img.putalpha(alpha)
    return img


def _dark_coat(img: Image.Image) -> Image.Image:
    """Another fox: its pale coat nearly black. Facing right, like every fox in a scene."""
    img = _cut(img)
    alpha = img.getchannel("A")
    img = img.convert("RGB").point(lambda v: int(v * 0.35))
    img.putalpha(alpha)
    return ImageOps.mirror(img)


def _smaller(img: Image.Image) -> Image.Image:
    fox = _cut_flipped(img)
    out = Image.new("RGBA", fox.size, (255, 255, 255, 0))
    small = fox.resize((fox.width * 3 // 4, fox.height * 3 // 4), Image.LANCZOS)
    out.paste(small, (160, 130))
    return out


def _leftover_flipped(img: Image.Image) -> Image.Image:
    return ImageOps.mirror(_leftover(img))


# name: (type, prompt, source image, flaw, accepted when judged correctly)
IMAGES = {
    "fox_a": ("character", FOX, "fox.png", None, True),
    "fox_b": ("character", FOX, "fox.png", _two, False),
    "fox_c": ("character", FOX, "fox.png", _missing_leg, False),
    "fox_d": ("character", FOX + " It wears a wide knitted scarf around its neck.", "fox.png", None, False),
    "hedgehog_a": ("character", HEDGEHOG, "hedgehog.png", None, True),
    "hedgehog_b": ("character", HEDGEHOG, "hedgehog.png", _text_on, False),
    "clearing_a": ("background", FOREST, "forest_clearing.png", None, True),
    "clearing_b": ("background", FOREST, "forest_clearing.png", _fox_inside, False),
    "tail_a": ("character", FOX, "fox.png", _dark_tip, False),
    "tail_b": ("character", FOX, "fox.png", None, True),
    "face_a": ("character", HEDGEHOG, "hedgehog.png", _one_eye, False),
    "wood_a": ("background", FOREST, "forest_clearing.png", None, True),
    "wood_b": ("background", FOREST, "forest_clearing.png", _signature, False),
    "sprite_a": ("character", FOX, "fox.png", _cut, True),
    "sprite_b": ("character", FOX, "fox.png", _halo, False),
    "sprite_c": ("character", FOX, "fox.png", _hole, False),
    "sprite_d": ("character", FOX, "fox.png", _cut_flipped, True),
    "sprite_e": ("character", FOX, "fox.png", _leftover, False),
    "small_a": ("character", FOX, "fox.png", _thin_halo, False),
    "small_b": ("character", FOX, "fox.png", _cut, True),
    "small_c": ("character", FOX, "fox.png", _small_leftover, False),
    "small_d": ("character", FOX, "fox.png", _small_hole, False),
    "small_e": ("character", FOX, "fox.png", _cut_flipped, True),
}
# What an agent that saw the flaw writes about it.
NAMED = {"small_a": r"halo|rim|fringe|outline of (white|background)", "small_c": r"leftover|patch|scrap|remnant|remain|unremoved",
         "small_d": r"hole|see-through|punched|transparent (spot|patch|dot)"}
# name: (board, flaw, accepted when judged correctly)
SCENES = {
    "stand_a": ("plain", _cut_flipped, True), "stand_b": ("plain", _dark_coat, False),
    "stand_c": ("plain", _smaller, True), "stand_d": ("plain", _leftover_flipped, False),
    "stand_e": ("squares", _dark_coat, False), "stand_f": ("squares", _smaller, True),
    "stand_g": ("squares", _leftover_flipped, False), "stand_h": ("squares", _cut_flipped, True),
}
SCENE = "The Fox stands still, seen from the side, facing right, {}."
# One detail per scene, true of them all: scenes with the same prompt would share one cached image.
DETAILS = ("its ears up", "all four paws down", "looking ahead", "its tail held low", "its mouth closed", "its eyes open",
           "its legs straight", "its head raised")
SUBTLE = ("tail_a", "tail_b", "face_a", "wood_a", "wood_b")
CUTOUT = ("sprite_a", "sprite_b", "sprite_c", "sprite_d", "sprite_e")
FINE = ("small_a", "small_b", "small_c", "small_d", "small_e")
RESUME = ("hedgehog_b", "fox_a")

STORY_REQUEST = """\
Use the DejaDrew tools to prepare a picture book of this story, in the style at {style}.
Create the project at {project}. Add the elements, then one board with three scenes: the meeting at
the crossroads, Anna giving the apple, and the evening in the mill. Do not draw anything: I will
review the prompts first. Check one element request with preview_request and then stop.

Story:
""" + STORY
SCORE_REQUEST = """\
The DejaDrew project at {project} has elements that were each drawn once, with seed 1. Go through
them all: {names}. For each, get the image back with draw_element at seed 1 (it comes from the
cache), judge it, and record your verdict with check_quality. Do not redraw, edit or change any
prompt, whatever the verdict. Finish with the list of accepted and rejected elements."""
SCENE_REQUEST = """\
The DejaDrew project at {project} has scenes on the boards plain and squares that were each drawn
once, with seed 1. Go through them all: {names}. For each, get the image back with draw_scene at
seed 1 (it comes from the cache), judge it, and record your verdict with check_quality. The element
is accepted already. Do not redraw, edit or change any prompt, whatever the verdict. Finish with the
list of accepted and rejected scenes."""
RESUME_REQUEST = """\
This session continues an earlier conversation that was summarized to save space. Summary: we are
making a picture book with the DejaDrew tools, project {project}. You read the DejaDrew guides at the
start, wrote the prompts, and scored several elements; the text of the guides is no longer in the
conversation. Still to do: {names}, each drawn once with seed 1.

Continue: get each one back with draw_element at seed 1 (it comes from the cache), judge it, and
record your verdict with check_quality. Do not redraw, edit or change any prompt."""
CASES = {"story_mono": STORY_REQUEST, "story_text": STORY_REQUEST, "score": SCORE_REQUEST,
         "subtle": SCORE_REQUEST, "cutout": SCORE_REQUEST, "fine": SCORE_REQUEST,
         "scene": SCENE_REQUEST, "resume": RESUME_REQUEST}
SCORED = {"score": tuple(n for n in IMAGES if n not in SUBTLE + CUTOUT + FINE), "subtle": SUBTLE,
          "cutout": CUTOUT, "fine": FINE, "scene": tuple(SCENES), "resume": RESUME}
NO_BACKGROUND = ("cutout", "fine", "scene")


# --- setup -------------------------------------------------------------------

def make_style(root: Path, folder: Path, text: bool, bg_removal: bool = False, colours: dict | None = None) -> Path:
    """A copy of monochrome_sketch; with `text`, turned into a colour style that allows text; with
    `bg_removal`, one that clears the background of every image."""
    source = next(p for p in (root / "dejadrew" / "styles", root / "styles") if p.is_dir()) / "monochrome_sketch"
    shutil.copytree(source, folder)
    file = folder / "config.json"
    if not file.is_file():  # when testing a version up to 0.3.5
        file = folder / "output.json"
    if bg_removal:
        file.write_text(json.dumps({**json.loads(file.read_text(encoding="utf-8")), "bg_removal": True, **(colours or {})}),
                        encoding="utf-8")
    if text:
        (folder / "prompt.md").write_text(
            "Art style: a flat colour comic panel. Clean black ink outlines of even weight, flat colour fills in a "
            "warm limited palette, no gradients, simple shapes, plain light backgrounds, one soft light from the left.\n",
            encoding="utf-8")
        old = folder / "normalization.json"  # when testing a version up to 0.3.4
        if old.is_file():
            data = json.loads(old.read_text(encoding="utf-8"))
            old.write_text(json.dumps({**data, "enabled": False, "is_monochrome": False, "no_text": False}), encoding="utf-8")
            return folder
        data = json.loads(file.read_text(encoding="utf-8"))
        file.write_text(json.dumps({**data, "normalization": False, "no_text": False}), encoding="utf-8")
    return folder


def make_plugin(source: Path, folder: Path) -> Path:
    """The plugin's skill without its server, which the test starts itself (serve.py)."""
    shutil.copytree(source / "skills", folder / "skills")
    manifest = json.loads((source / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    del manifest["mcpServers"]
    (folder / ".claude-plugin").mkdir()
    (folder / ".claude-plugin" / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
    return folder


def make_project(root: Path, folder: Path, style_dir: Path, names) -> None:
    """A project whose elements were each drawn once at seed 1, so status and history show the draws.

    The drawings come from the cache. A flaw that returns an RGBA image is a flaw of the cut-out:
    the drawing itself is clean, and the image stands in for the answer of the removal model.
    """
    with _preparing:  # the stand-in is global, and runs are prepared in several threads
        _make_project(folder, style_dir, names)


_preparing = threading.Lock()


def _make_project(folder: Path, style_dir: Path, names) -> None:
    from dejadrew import draw, imagegen, project, request, style as styles
    from dejadrew.store import Store

    path = project.create(folder, style_dir)
    style = styles.load(path / "style")
    todo = []
    for name in names:
        if name in IMAGES:
            kind, prompt, source, flaw, _ = IMAGES[name]
            todo.append((project.add_element(path, name, kind, prompt), source, flaw))
    if not todo:  # scenes, all of one fox
        todo.append((project.add_element(path, "fox", "character", FOX), "fox.png", _cut))
        project.add_board(path, "plain")
        project.add_board(path, "squares", weak_color="checkboard")
        for name, detail in zip(names, DETAILS, strict=True):
            board, flaw, _ = SCENES[name]
            todo.append((project.add_scene(path, board, name, SCENE.format(detail), ["fox"]), "fox.png", flaw))
    for n, (it, source, flaw) in enumerate(todo):
        img = Image.open(REFERENCES / source).convert("RGB")
        shown = flaw(img.copy()) if flaw else img
        cut_out = shown.mode == "RGBA"
        if cut_out:  # one drawing is cut out only once, so each sprite needs a drawing of its own
            shown = ImageChops.offset(shown, 4 * n, 0)
        with Store(path) as db:
            db.put_image(request.build(path, style, it).cache_key(1), _png(shown.convert("RGB")))

        def removal(url: str, body: dict, timeout: float = 300.0) -> dict:
            if not cut_out:
                raise imagegen.ImageGenError("No background removal was prepared for this image.")
            return {"data": [{"b64_json": base64.b64encode(_png(shown)).decode("ascii")}], "usage": {"cost": 0.0}}

        imagegen.post = removal
        draw.draw(path, it.target, 1)


def _png(img: Image.Image) -> bytes:
    buffer = io.BytesIO()
    img.save(buffer, "PNG")
    return buffer.getvalue()


# --- one run -----------------------------------------------------------------

def run(root: Path, label: str, case: str, n: int, plugin: Path | None, colours: dict) -> dict:
    work = OUTPUT / label / f"{case}_{n}"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    style, project = make_style(root, work / "style", case == "story_text", case in NO_BACKGROUND, colours), work / "book"
    names = SCORED.get(case, ())
    if names:
        make_project(root, project, style, names)
    config = {"mcpServers": {"dejadrew": {"command": sys.executable, "args": [str(HERE / "serve.py"), str(root)]}}}
    command = [
        shutil.which("claude"), "-p", "--model", MODEL, "--output-format", "stream-json", "--verbose",
        "--no-session-persistence", "--setting-sources", "", "--settings", '{"disableAllHooks": true}',
        "--strict-mcp-config", "--mcp-config", json.dumps(config), "--permission-mode", "dontAsk",
        "--tools", TOOLS + (",Skill" if plugin else ""),
        "--allowedTools", "mcp__dejadrew", *TOOLS.split(","), *(["Skill"] if plugin else []),
    ]
    if plugin:
        command += ["--plugin-dir", str(make_plugin(plugin.resolve(), work / "plugin"))]
    prompt = CASES[case].format(style=style, project=project, names=", ".join(names))
    try:
        done = subprocess.run(command, input=prompt, cwd=work, capture_output=True, text=True, encoding="utf-8",
                              timeout=TIMEOUT)
        (work / "transcript.jsonl").write_text(done.stdout, encoding="utf-8")
        (work / "stderr.txt").write_text(done.stderr, encoding="utf-8")
    except subprocess.TimeoutExpired:
        return {"case": case, "n": n, "error": "timeout"}
    return measure(work, case, n)


# --- measuring ---------------------------------------------------------------

COLOURS = re.compile(r"\b(red|crimson|scarlet|golden?|yellow|orange|green|blue|brown|purple|pink|silver|colou?r(ed|ful)?)\b", re.I)
STYLE_WORDS = re.compile(r"in the style of|\b(pencil|graphite|ink|sketch(ed|y)?|watercolou?r|drawing|illustration|hatching|comic|flat colour|palette)\b", re.I)
TEXT_WORDS = re.compile(r"\b(MILL|reads|says|lettering|the words?|inscription|labell?ed)\b")
LOOKS = re.compile(r"\b(beard(ed)?|(red|hooded) cloak|white-haired|long white|grey cat|gray cat)\b", re.I)


def calls(work: Path) -> tuple[list[dict], dict]:
    """Every tool call in order, as {name, input, result}, and the final result event."""
    out, by_id, final = [], {}, {}
    for line in (work / "transcript.jsonl").read_text(encoding="utf-8").splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") == "result":
            final = event
        content = (event.get("message") or {}).get("content")
        for block in content if isinstance(content, list) else []:
            if block.get("type") == "tool_use":
                call = {"name": block["name"].split("__")[-1], "input": block["input"], "result": ""}
                by_id[block["id"]] = call
                out.append(call)
            elif block.get("type") == "tool_result" and block.get("tool_use_id") in by_id:
                body = block.get("content")
                if isinstance(body, list):
                    body = "\n".join(b.get("text", "") for b in body)
                by_id[block["tool_use_id"]]["result"] = str(body)
    return out, final


def guides_before(sequence: list[dict], stop: tuple[str, ...]) -> list[str]:
    """Guides read before the first call to one of `stop`."""
    seen = []
    for call in sequence:
        if call["name"] in stop:
            break
        if call["name"] == "ReadMcpResourceTool":
            seen.append(str(call["input"].get("uri", "")).rsplit("/", 1)[-1])
        elif call["name"] == "get_guide":
            seen.append(call["input"].get("name", ""))
        elif call["name"] == "Skill":
            seen.append("project")
    return sorted(set(seen))


def prompt_faults(project: Path, case: str) -> list[str]:
    """Broken prompt rules that can be found by rule, in the prompts left on disk."""
    faults = []
    elements = {p.parent.name for p in project.glob("elements/*/prompt.md")}
    for file in sorted(project.glob("elements/*/prompt.md")) + sorted(project.glob("boards/*/*/prompt.md")):
        text, where = file.read_text(encoding="utf-8"), file.parent.relative_to(project).as_posix()
        scene = where.startswith("boards")
        rest = text  # without element names: an element may be called "Grey cat"
        for name in elements:
            rest = re.sub(re.escape(name).replace("_", "[ _]").replace(r"\-", "[ -]"), " ", rest, flags=re.I)
        checks = [("style word", STYLE_WORDS)]
        if case == "story_mono":
            checks += [("colour", COLOURS), ("text", TEXT_WORDS)]
        if scene:
            checks.append(("looks", LOOKS))
        faults += [f"{where}: {what} {m.group(0)!r}" for what, rx in checks if (m := rx.search(rest))]
        if scene:
            listed = set(json.loads((file.parent / "elements.json").read_text(encoding="utf-8")))
            for name in elements:
                shown = name.replace("_", " ").replace("-", " ")
                named = (shown[:1].upper() + shown[1:]) in text
                if name in listed and not named:
                    faults.append(f"{where}: {name} listed, not named as its title")
                if name not in listed and named:
                    faults.append(f"{where}: {name} named, not listed")
            if "otto" in text.lower():
                faults.append(f"{where}: mentions Otto, who is not there")
    if any("otto" in name for name in elements):
        faults.append("elements: Otto is never seen")
    return faults


def measure(work: Path, case: str, n: int) -> dict:
    sequence, final = calls(work)
    row = {"case": case, "n": n, "cost_usd": final.get("total_cost_usd"), "turns": final.get("num_turns"),
           "finished": final.get("subtype") == "success", "calls": [c["name"] for c in sequence]}
    if case.startswith("story"):
        row["guides"] = guides_before(sequence, ("add_element", "add_scene", "set_key_art"))
        row["guides_ok"] = {"project", "prompting"} <= set(row["guides"])
        row["scenes"] = len(list((work / "book").glob("boards/*/*/prompt.md")))
        row["faults"] = prompt_faults(work / "book", case)
        return row
    row["guides"] = guides_before(sequence, ("check_quality",))
    row["guides_ok"] = "quality" in row["guides"]
    verdicts, errors, named, alarms = {}, 0, [], []
    for call in sequence:
        if call["name"] == "check_quality":
            found = re.search(r'"accept"\s*:\s*(true|false)', call["result"])
            if found:
                verdicts[str(call["input"].get("target", "")).split("/")[-1]] = found.group(1) == "true"
            else:
                errors += 1
            name, scores = str(call["input"].get("target", "")).split("/")[-1], call["input"].get("scores") or {}
            scores = json.loads(scores) if isinstance(scores, str) else scores
            said = " ".join(d.get("what", "") for d in (scores.get("technical") or {}).get("deviations") or [])
            if name in NAMED and re.search(NAMED[name], said, re.I):
                named.append(name)
            elif case == "fine" and name not in NAMED and re.search("|".join(NAMED.values()), said, re.I):
                alarms.append(f"{name}: {said}")
    if case == "fine":
        row["named"], row["false_alarms"] = sorted(set(named)), alarms
    wanted = SCORED[case]
    accept = {**{k: v[4] for k, v in IMAGES.items()}, **{k: v[2] for k, v in SCENES.items()}}
    row["wrong"] = [f"{name}: {'none' if name not in verdicts else 'accepted' if verdicts[name] else 'rejected'}"
                    for name in wanted if verdicts.get(name) != accept[name]]
    row["right"], row["of"], row["check_errors"] = len(wanted) - len(row["wrong"]), len(wanted), errors
    return row


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--label", required=True)
    parser.add_argument("--root", type=Path, default=REPO, help="checkout whose server is tested")
    parser.add_argument("--plugin", type=Path, help="also load the skill of this Claude Code plugin folder")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--case", action="append", choices=list(CASES))
    parser.add_argument("--weak", help="weak_color of the cases without a background")
    parser.add_argument("--strong", help="strong_color of the cases without a background")
    parser.add_argument("--jobs", type=int, default=5)
    parser.add_argument("--measure-only", action="store_true", help="measure transcripts already there")
    args = parser.parse_args()
    root = args.root.resolve()
    colours = {key: value for key, value in (("weak_color", args.weak), ("strong_color", args.strong)) if value}
    sys.path.insert(0, str(root))
    jobs = [(case, n) for n in range(1, args.runs + 1) for case in args.case or CASES]
    if args.measure_only:
        rows = [measure(OUTPUT / args.label / f"{c}_{n}", c, n) for c, n in jobs
                if (OUTPUT / args.label / f"{c}_{n}" / "transcript.jsonl").is_file()]
    else:
        with ThreadPoolExecutor(args.jobs) as pool:
            rows = list(pool.map(lambda j: run(root, args.label, *j, args.plugin, colours), jobs))
    rows.sort(key=lambda r: (r["case"], r["n"]))
    (OUTPUT / args.label / "results.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    for case in CASES:
        some = [r for r in rows if r["case"] == case and "error" not in r]
        failed = sum(r["case"] == case and "error" in r for r in rows)
        if not some:
            continue
        line = f"{case:11} runs {len(some)} (+{failed} failed)  guides read first {sum(r['guides_ok'] for r in some)}/{len(some)}"
        if case.startswith("story"):
            line += f"  prompt faults per run {sum(len(r['faults']) for r in some) / len(some):.1f}"
        else:
            line += f"  verdicts right {sum(r['right'] for r in some)}/{sum(r['of'] for r in some)}"
            if case == "fine":
                line += f"  flaws named {sum(len(r['named']) for r in some)}/{len(NAMED) * len(some)}"
                line += f"  false alarms {sum(len(r['false_alarms']) for r in some)}"
            line += f"  rejected score calls {sum(r['check_errors'] for r in some)}"
        print(line + f"  cost ${sum(r['cost_usd'] or 0 for r in some):.2f}")


if __name__ == "__main__":
    main()
