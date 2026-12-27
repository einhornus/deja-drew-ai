"""Check the server offline: guides, styles, key lookup, warnings, retries, restore, scoring.

The image and background removal calls are replaced by stubs, so nothing is sent or billed. Prints one line per check
and exits with 1 when any fails.

    python tests/test_offline/test.py
"""

from __future__ import annotations

import asyncio
import base64
import dataclasses
import io
import json
import re
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))

from dejadrew import backdrop, background, config, draw, guides, imagegen, normalize, project, prompts, quality, request, server, sizes  # noqa: E402
from dejadrew import style as styles  # noqa: E402
from dejadrew.store import Store  # noqa: E402

# input_hash of the fox below, with monochrome_sketch at 1376x768. It changes only when the request text or the style does,
# and then every image drawn before becomes stale.
FOX_HASH = "3a6fb691c6bfe0b76104dcc36fd5f07df3ccaeeeaa0a53ddee14dcdce1d6ecd4"
FOX = "A slender fox with a long bushy tail."

failed = []


def offline(*args, **kwargs):
    raise AssertionError("an offline check tried to reach the network")


imagegen.httpx.post = imagegen.httpx.get = offline  # a missing stub fails here instead of being billed


def check(name: str, ok: bool, detail="") -> None:
    print(f"{'ok  ' if ok else 'FAIL'} {name}" + (f": {detail}" if not ok else ""))
    if not ok:
        failed.append(name)


def png(shade: int, size: tuple[int, int] = (1376, 768)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, (shade,) * 3).save(buffer, "PNG")
    return buffer.getvalue()


def score(value: int, *severities: str) -> quality.CriterionScore:
    return quality.CriterionScore(
        reasoning="one two three four five six seven eight nine ten",
        deviations=[{"severity": s, "what": "x"} for s in severities], score=value)


def test_guides() -> None:
    for name in guides.GUIDES:
        check(f"guide {name}", len(guides.read(name)) > 500)
    for name in {c for used in quality._APPLIES.values() for c in used}:
        check(f"judge paragraph of {name}", guides.judge(name).startswith("Judge only"))
    left = [p.name for p in config.RULES_DIR.glob("*.md") if "dejadrew://" in p.read_text(encoding="utf-8")]
    check("guides name the tool, not the resource", not left, left)


def test_bands() -> None:
    """The bands the code enforces are the ones the quality guide shows."""
    table = guides.read("quality").split("## The shared scale")[1].split("**Placement")[0]
    shown = [cell for line in table.splitlines() for cell in [line.strip("| ").split("|")[-1].strip()] if cell[:1].isdigit()]
    check("scale matches the guide", shown == [f"{lo}-{hi}" for *_, lo, hi, _ in reversed(quality.BANDS)], shown)
    for severities, wanted in (((), (95, 100)), (("minor",) * 2, (85, 94)), (("minor",) * 3, (70, 84)),
                               (("major", "minor"), (50, 69)), (("major",) * 2, (25, 49)), (("critical",), (0, 24))):
        found = quality.band([quality.Deviation(severity=s, what="x") for s in severities])
        check(f"band of {severities}", found == wanted, found)


def test_plugin() -> None:
    sys.path.insert(0, str(REPO / "scripts"))
    import plugin

    found = plugin.problems()
    check("plugin files are up to date", not found, found)
    manifest = json.loads((REPO / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    args = manifest["mcpServers"]["dejadrew"]["args"]
    check("the plugin runs from its own folder with locked libraries", "${CLAUDE_PLUGIN_ROOT}" in args and "--frozen" in args)
    head = plugin.SKILL.read_text(encoding="utf-8").split("---")[1]
    check("skill description fits the listing", 200 < len(head) < 1536, len(head))


def test_tools() -> None:
    async def listed():
        from mcp import Client

        async with Client(server.mcp) as client:
            guide = await client.call_tool("get_guide", {"name": "quality"})
            return (await client.list_tools()).tools, guide

    tools, guide = asyncio.run(listed())
    check("every tool has a title and hints", all(
        t.annotations and t.annotations.title and t.annotations.read_only_hint is not None for t in tools))
    costly = {t.name for t in tools if t.annotations.open_world_hint}
    check("only draws and edits are marked as costly", costly == {
        "draw_style_sample", *(f"{v}_{k}" for v in ("draw", "edit") for k in ("key_art", "element", "scene"))}, costly)
    check("get_guide returns the text once", guide.content[0].text == guides.read("quality")
          and guide.structured_content is None)


def test_key(tmp: Path) -> None:
    home, work = tmp / "home", tmp / "work"
    home.mkdir(), work.mkdir()
    before, cwd = dict(os.environ), os.getcwd()
    try:
        os.environ.update(HOME=str(home), USERPROFILE=str(home))
        os.environ.pop(config.KEY_NAME, None)
        os.chdir(work)
        check("no key", config.api_key() is None)
        code = "from dejadrew.cli import main; import sys; sys.exit(main(['key']))"
        env = {**os.environ, "PYTHONPATH": str(REPO)}
        done = subprocess.run([sys.executable, "-c", code], input="user-key\n", text=True, capture_output=True, env=env)
        check("dejadrew key stores it, never prints it", done.returncode == 0 and config.api_key() == "user-key"
              and "user-key" not in done.stdout + done.stderr, done.stderr)
        (work / ".env").write_text("OPENROUTER_API_KEY=project-key\n")
        check(".env before the user's file", config.api_key() == "project-key")
        for empty in ("", "  ", "${user_config.openrouter_api_key}"):
            os.environ[config.KEY_NAME] = empty
            check(f"unusable value {empty!r} hides nothing", config.api_key() == "project-key")
        os.environ[config.KEY_NAME] = "env-key"
        check("environment first", config.api_key() == "env-key")
        config.save_key("other")
        check("saving again replaces the key", config.key_file().read_text().count(config.KEY_NAME) == 1)
    finally:
        os.chdir(cwd)
        os.environ.clear()
        os.environ.update(before)


def test_style_copy(tmp: Path) -> None:
    """A project takes the style's own files, not the images it was made from."""
    source = tmp / "style"
    styles.copy(config.STYLES_DIR / "monochrome_sketch", source)
    for name in ("references", "samples", ".dejadrew"):
        (source / name).mkdir()
        (source / name / "x.png").write_bytes(b"x")
    root = project.create(tmp / "copied", source)
    names = {p.name for p in (root / "style").iterdir()}
    check("a project's style has no references or samples", names == {
        "prompt.md", "config.json", "reference.png"}, names)


def strokes(width: int, shade: int) -> Image.Image:
    """A drawing of plain vertical lines."""
    img = Image.new("RGB", (1376, 768), "white")
    pen = ImageDraw.Draw(img)
    for x in range(80, 1240, 40):
        pen.line((x, 80, x, 640), fill=(shade,) * 3, width=width)
    return img


def test_normalization(tmp: Path) -> None:
    """The look is measured from reference.png at each call and never stored."""
    thin, thick, blank = tmp / "thin.png", tmp / "thick.png", tmp / "blank.png"
    strokes(2, 150).save(thin), strokes(5, 20).save(thick), Image.new("RGB", (1376, 768), "white").save(blank)

    source = styles.write(tmp / "lines", "Ink lines.", 1376, 768, "google/gemini-3-pro-image", None, thin,
                          normalization=True)
    root = project.create(tmp / "normalized", source.path)
    file, reference = root / "style" / "config.json", root / "style" / "reference.png"
    stored = json.loads(file.read_text())
    check("config.json holds every setting", stored == {
        **styles.DEFAULTS, "model": "google/gemini-3-pro-image", "width": 1376, "height": 768, "normalization": True}
        and list(stored) == list(styles.CONFIG_KEYS), stored)

    def result() -> bytes:
        image = tmp / "import.png"
        strokes(3, 90).save(image)
        draw.normalize_file(root, image)
        return image.read_bytes()

    before = result()
    folder = root / "style"
    part = lambda *keys: json.dumps({key: stored[key] for key in keys})
    asks = ("scene_thresholds", "reference_thresholds", "scene_attempts", "reference_attempts")
    (folder / "model.json").write_text(part("model", "quality", "max_reference_images", "reference_order"))
    (folder / "quality.json").write_text(part(*asks))
    (folder / "output.json").write_text(part("width", "height", "normalization", "no_text", "bg_removal"))
    file.unlink()
    check("a style of 0.3.5 still works", result() == before and styles.load(folder).describe()["config"] == stored)
    file.write_text('{"scene_attempts": 7, "scene_thresholds": {"style": 91}}')
    found = styles.load(folder).describe()["config"]
    check("a config.json next to its files wins, setting by setting", found == {
        **stored, "scene_attempts": 7, "scene_thresholds": {**stored["scene_thresholds"], "style": 91}}, found)
    (folder / "output.json").unlink()
    (folder / "size.json").write_text(json.dumps({"width": 1376, "height": 768}))
    (folder / "normalization.json").write_text(json.dumps({
        "enabled": True, "is_monochrome": False, "transparent": False, "no_text": False,
        "stroke_width": 9.0, "line_values": [0.9], "width_strength": 0.1}))
    check("so does one of 0.3.4", result() == before and styles.load(folder).describe()["config"] == {**found, "no_text": False})
    styles.write_config(folder, {"scene_attempts": 5})
    check("writing a setting moves them all to config.json", {p.name for p in folder.iterdir()} == {
        "prompt.md", "config.json", "reference.png"} and styles.load(folder).describe()["config"] == {
        **found, "no_text": False, "scene_attempts": 5})
    for bad in ({**stored, "stroke_width": 9.0}, {**stored, "bg_removal": "yes"}, {**stored, "width": 0},
                {**stored, "weak_color": "whitish"}, {**stored, "strong_color": "checkboard"},
                {**stored, "weak_color": "#ff000080"}, {**stored, "weak_color": 5}, {**stored, "weak_color": "#F0F"},
                {"normalization": True}, {**stored, "model": " "}, {**stored, "model": "openai/gpt-5.4-image-2"},
                {**stored, "quality": "best"}, {**stored, "max_reference_images": 0}, {**stored, "reference_order": ["style"]},
                {**stored, "scene_attempts": True}, {**stored, "attempts": 5}, {**stored, "scene_thresholds": None},
                {**stored, "scene_thresholds": {"description": 80}}, {**stored, "reference_thresholds": {"style": 101}},
                {k: v for k, v in stored.items() if k != "reference_thresholds"}):
        file.write_text(json.dumps(bad))
        try:
            styles.load(root / "style")
            check(f"config.json refuses {bad}", False)
        except ValueError:
            check(f"config.json refuses {bad}", True)
    file.write_text(json.dumps(stored))
    strokes(5, 20).save(reference)
    after = result()
    mean = [Image.open(io.BytesIO(data)).convert("L").resize((1, 1), Image.BOX).getpixel((0, 0)) for data in (before, after)]
    check("a new reference takes effect at once", mean[1] < mean[0], mean)
    calls = []
    imagegen.generate = lambda *args: calls.append(args)
    Image.open(blank).save(reference)
    project.add_element(root, "fox", "character", FOX)
    try:
        draw.draw(root, "elements/fox", 1)
        check("an unmeasurable reference fails before paying", False)
    except ValueError as exc:
        check("an unmeasurable reference fails before paying", not calls and "too few strokes" in str(exc), exc)


def test_monochrome(tmp: Path) -> None:
    """Colour is read from reference.png: tinted paper is not colour, a small red accent is."""
    found = {name: styles.load(path).monochrome for name, path in styles.bundled().items()}
    check("only the pencil style is monochrome", [n for n, mono in found.items() if mono] == ["monochrome_sketch"], found)
    for name, paper, wanted in (("aged", (240, 228, 205), True), ("brown", (170, 155, 125), True),
                                ("yellow", (250, 210, 40), False)):
        sheet = Image.new("RGB", (1376, 768), paper)
        ImageDraw.Draw(sheet).rectangle((300, 200, 700, 500), fill=tuple(v // 4 for v in paper))
        sheet.save(tmp / "paper.png")
        check(f"{name} paper is {'' if wanted else 'not '}monochrome", normalize.is_monochrome(tmp / "paper.png") == wanted)
    sheet = Image.new("RGB", (1376, 768), (240, 228, 205))
    ImageDraw.Draw(sheet).rectangle((900, 300, 960, 360), fill=(200, 30, 30))
    sheet.save(tmp / "accent.png")
    check("a small red accent is colour", not normalize.is_monochrome(tmp / "accent.png"))


def cut_out(url: str, body: dict, timeout: float = 300.0) -> dict:
    """Stands in for the removal model: clears what is white, with the faint residue the real one leaves."""
    cut_out.calls.append(body)
    img = imagegen.decode(base64.b64decode(body["input_references"][0]["image_url"]["url"].split(",", 1)[1]))
    img.putalpha(img.convert("L").point(lambda v: 5 if v > 250 else 250))
    buffer = io.BytesIO()
    img.save(buffer, "PNG")
    return {"data": [{"b64_json": base64.b64encode(buffer.getvalue()).decode()}], "usage": {"cost": 0.01}}


def test_bg_removal(tmp: Path) -> None:
    """bg_removal reaches the saved image, its tags and the references sent later."""
    imagegen.post, cut_out.calls = cut_out, []
    style = styles.write(tmp / "sprites", "Flat shapes.", 1376, 768, "google/gemini-3-pro-image", None,
                         config.STYLES_DIR / "soviet_poster" / "reference.png", bg_removal=True)
    root = project.create(tmp / "game", style.path)
    raw = io.BytesIO()
    sheet = Image.new("RGB", (1376, 768), "white")
    ImageDraw.Draw(sheet).ellipse((400, 160, 800, 560), fill=(200, 40, 40))
    sheet.save(raw, "PNG")
    imagegen.generate = lambda *args: (raw.getvalue(), 0.04)
    fox = project.add_element(root, "fox", "character", FOX)

    def broken(*args) -> dict:
        raise imagegen.ImageGenError("out of credit")

    imagegen.post, cut_out.calls = broken, []
    try:
        draw.draw(root, "elements/fox", 1)
        check("a failed removal is an error", False)
    except imagegen.ImageGenError as exc:
        check("a failed removal is an error", "out of credit" in str(exc) and not fox.image.exists(), exc)
    imagegen.post = cut_out
    result, _ = draw.draw(root, "elements/fox", 1)
    check("and the next call pays for the removal only", (result["cached"], result["cost"]) == (True, 0.01), result)
    result, _ = draw.draw(root, "elements/fox", 1)
    check("a cut-out is paid for once", (result["cost"], len(cut_out.calls)) == (0.0, 1), result)
    result, _ = draw.draw(root, "elements/fox", 2)
    check("the same drawing is not cut out twice", (result["cost"], len(cut_out.calls)) == (0.04, 1), result)
    spend = quality.status(root)["spend"]
    check("spend counts removals", (spend["cost"], spend["bg_removals"]) == (0.09, 1), spend)
    paid = len(cut_out.calls)
    with Store(root) as db:
        for size in ((64, 128), (5504, 3072)):
            try:
                background.remove(Image.new("RGB", size, "red"), db)
                check(f"removal refuses {size} instead of resizing", False)
            except ValueError as exc:
                check(f"removal refuses {size} instead of resizing", "never resizes" in str(exc) and len(cut_out.calls) == paid, exc)
    image = Image.open(fox.image)
    tags = project.read_tags(fox.image)
    check("a drawn image loses its background", image.mode == "RGBA" and image.getpixel((5, 5)) == (255, 255, 255, 0)
          and image.getpixel((600, 360))[3] == 255, image.mode)
    check("tags say what ran", (tags["normalized"], tags["bg_removed"]) == ("0", "1"), tags)
    sent = Image.open(io.BytesIO(base64.b64decode(imagegen.message_content(["Fox", fox.image, "Draw."])[1]["image_url"]["url"].split(",", 1)[1])))
    check("a transparent reference is sent on white", sent.mode == "RGB" and sent.getpixel((5, 5)) == (255, 255, 255))
    shown, note = backdrop.sheet(image, "white", "magenta")
    check("the agent sees it on white and on a colour", shown.mode == "RGB" and shown.size == (1376, 1552)
          and shown.getpixel((5, 5)) == (255, 255, 255) and shown.getpixel((5, 789)) == (255, 0, 255)
          and "on white (top)" in note, (shown.size, note))
    result, seen = draw.draw(root, "elements/fox", 1)
    check("a draw returns that picture, not the transparent one", Image.open(io.BytesIO(seen)).mode == "RGB"
          and result["view"] == note, result)
    before = fox.image.read_bytes()
    again = draw.normalize_file(root, fox.image)
    check("an image already done is left alone", not again["bg_removed"] and fox.image.read_bytes() == before, again)
    imported = tmp / "imported.png"
    sheet.save(imported)
    out = draw.normalize_file(root, imported)
    check("an imported image loses its background", out["bg_removed"] and not out["normalized"]
          and Image.open(imported).mode == "RGBA", out)


def test_removal_then_normalization(tmp: Path) -> None:
    """The background goes first; what is left is normalized as it looks on white, its alpha untouched."""
    def on_dark(url: str, body: dict, timeout: float = 300.0) -> dict:
        """The removal model for a drawing on a dark blue backdrop."""
        on_dark.sent.append(imagegen.decode(base64.b64decode(body["input_references"][0]["image_url"]["url"].split(",", 1)[1])))
        img = on_dark.sent[-1].copy()
        rgb = np.asarray(img).astype(int)
        img.putalpha(Image.fromarray(np.where(np.abs(rgb - (20, 30, 90)).sum(axis=-1) < 30, 0, 255).astype(np.uint8)))
        buffer = io.BytesIO()
        img.save(buffer, "PNG")
        return {"data": [{"b64_json": base64.b64encode(buffer.getvalue()).decode()}], "usage": {"cost": 0.01}}

    on_dark.sent = []
    imagegen.post = on_dark
    raw = Image.new("RGB", (1600, 900), (20, 30, 90))
    pen = ImageDraw.Draw(raw)
    pen.rounded_rectangle((300, 150, 1300, 750), 80, fill=(240, 240, 240), outline=(30, 30, 30), width=9)
    for x in range(400, 1240, 40):
        pen.line((x, 250, x, 650), fill=(90, 90, 90), width=3)
    raw.save(tmp / "raw.png")

    def make() -> styles.Style:
        return styles.write(tmp / "cards", "Ink lines.", 1376, 768, "google/gemini-3-pro-image", None, tmp / "raw.png",
                            normalization=True, bg_removal=True)

    style = make()
    reference = Image.open(style.reference)
    check("create_style removes the background of the reference", reference.mode == "RGBA"
          and reference.getpixel((5, 5))[3] == 0 and Image.open(tmp / "raw.png").mode == "RGB", reference.mode)
    make()
    check("and pays for it once", len(on_dark.sent) == 1, len(on_dark.sent))
    styles.write(tmp / "cards", "Ink lines.", 1376, 768, "google/gemini-3-pro-image", None, style.reference, bg_removal=True)
    check("a reference already cut out is kept", len(on_dark.sent) == 1 and Image.open(style.reference).mode == "RGBA")
    make()

    imagegen.post = offline
    try:
        styles.write(tmp / "never", "Ink lines.", 1376, 768, "google/gemini-3-pro-image", None, tmp / "raw.png", bg_removal=True)
        check("a failed removal writes no style", False)
    except AssertionError:
        check("a failed removal writes no style", not (tmp / "never" / "prompt.md").exists())
    imagegen.post = on_dark

    root = project.create(tmp / "deck", style.path)
    project.add_element(root, "fox", "character", FOX)
    project.add_element(root, "mill", "background", "A stone mill by a river.")
    imagegen.generate = lambda *args: ((tmp / "raw.png").read_bytes(), 0.04)
    on_dark.sent = []
    draw.draw(root, "elements/fox", 1)
    draw.draw(root, "elements/mill", 1)
    check("removal gets the image as drawn, before normalization", len(on_dark.sent) == 1
          and np.array_equal(np.asarray(on_dark.sent[0]), np.asarray(raw)), len(on_dark.sent))
    fox, mill = (project.item(root, f"elements/{name}").image for name in ("fox", "mill"))
    tags = project.read_tags(fox)
    check("both steps ran", (tags["normalized"], tags["bg_removed"]) == ("1", "1"), tags)
    check("a place loses its background too", project.read_tags(mill)["bg_removed"] == "1")
    result = np.asarray(Image.open(fox))
    check("the backdrop does not turn the drawing negative", result[375, 820, :3].min() > 200, result[375, 820])
    check("cleared pixels are white", (result[result[..., 3] == 0] == (255, 255, 255, 0)).all())
    rim = result[450, 300:306]
    check("the outline keeps its outer edge", rim[rim[:, 3] == 255][0][:3].max() < 160, rim.tolist())

    cut = Image.open(style.reference).resize((1376, 768))
    look = normalize.measure(style.reference)
    for mono in (True, False):
        for width in (0.5, 9.0):
            out = normalize.apply_image(cut, dataclasses.replace(look, stroke_width=width), monochrome=mono)
            check(f"normalizing to {width} px keeps the alpha ({'gray' if mono else 'colour'})",
                  out.mode == "RGBA" and out.getchannel("A").tobytes() == cut.getchannel("A").tobytes())

    on_dark.sent = []
    imported = tmp / "sprite.png"
    cut.save(imported)
    out = draw.normalize_file(root, imported)
    check("an imported cut-out is normalized without removing again", not on_dark.sent and out["normalized"]
          and out["cost"] == 0.0 and normalize.is_cut_out(Image.open(imported)), out)
    (root / "elements" / "mill" / "config.json").write_text('{"bg_removal": false}')
    draw.draw(root, "elements/mill", 1)
    check("one item can keep its background", Image.open(mill).mode == "RGB"
          and project.read_tags(mill)["bg_removed"] == "0")


def test_backdrops(tmp: Path) -> None:
    """weak_color goes behind references and the first scoring panel, strong_color behind the second."""
    root = project.create(tmp / "colours", "monochrome_sketch")
    style = styles.load(root / "style")
    fox, mill = project.add_element(root, "fox", "character", FOX), project.add_element(root, "mill", "background", "A mill.")
    sprite = Image.new("RGBA", (1376, 768), (255, 255, 255, 0))
    ImageDraw.Draw(sprite).ellipse((400, 160, 800, 560), fill=(200, 40, 40, 255))
    sprite.save(fox.image), Image.new("RGB", (1376, 768), "gray").save(mill.image)
    for board, elements in (("sprites", ["fox"]), ("places", ["mill"])):
        project.add_board(root, board)
        project.add_scene(root, board, "s", "The Fox sits." if board == "sprites" else "The Mill at dusk.", elements)
    both = [project.item(root, f"boards/{board}/s") for board in ("sprites", "places")]

    def hashes() -> list[str]:
        return [request.build(root, style, it).input_hash for it in both]

    def sent() -> Image.Image:
        """The fox as the image model gets it for its scene."""
        req = request.build(root, style, both[0])
        found = [p["image_url"]["url"] for p in imagegen.message_content(req.parts, req.weak_color) if p["type"] == "image_url"]
        return Image.open(io.BytesIO(base64.b64decode(found[-1].split(",", 1)[1])))

    def set_all(**colours) -> None:
        for board in ("sprites", "places"):
            project.add_board(root, board, **colours)

    white = hashes()
    check("references are on white by default", sent().getpixel((5, 5)) == (255, 255, 255))
    set_all(weak_color="#FFF", strong_color="lime")
    check("another spelling of white, or another strong colour, makes nothing stale", hashes() == white)
    set_all(weak_color="teal")
    teal = hashes()
    check("weak_color goes behind a transparent reference", sent().mode == "RGB" and sent().getpixel((5, 5)) == (0, 128, 128)
          and sent().getpixel((600, 360)) == (200, 40, 40), sent().getpixel((5, 5)))
    check("and makes stale only what is drawn from one", teal[0] != white[0] and teal[1] == white[1])
    set_all(weak_color="checkboard")
    squares = {sent().getpixel((x, 5)) for x in (5, 21)}
    check("checkboard is a pattern", squares == {(255,) * 3, (204,) * 3} and hashes()[0] not in (white[0], teal[0]), squares)

    got = []
    imagegen.generate = lambda *args: got.append(args) or (png(200), 0.04)
    draw.draw(root, both[0].target, 1)
    check("a draw passes weak_color on", got[0][5] == "checkboard", got[0][3:])
    set_all(weak_color="teal")
    result, _ = draw.draw(root, both[0].target, 1)
    check("a cached image drawn on another weak_color is not reused", not result["cached"] and got[1][5] == "teal")

    (fox.dir / "config.json").write_text('{"weak_color": "teal", "strong_color": "lime"}')
    before = fox.image.read_bytes()
    result, seen = draw.view(root, fox.image)
    seen = Image.open(io.BytesIO(seen))
    check("view_image shows both colours of the item", result["transparent"] and "teal (top)" in result["view"]
          and seen.getpixel((5, 5)) == (0, 128, 128) and seen.getpixel((5, 789)) == (0, 255, 0), result)
    check("and changes no file", fox.image.read_bytes() == before)
    result, seen = draw.view(root, mill.image)
    check("an opaque image is shown as it is", not result["transparent"] and "view" not in result
          and Image.open(io.BytesIO(seen)).size == (1376, 768), result)
    how = [quality.brief(root, style, it)["how"] for it in both]
    check("scoring points to view_image only for transparent files", "view_image" in how[0] and "view_image" not in how[1])
    try:
        project.add_board(root, "sprites", strong_color="#008080")
        project.styled(root, style, both[0].dir)
        check("the same colour twice is refused", False)
    except ValueError as exc:
        check("the same colour twice is refused", "weak_color and strong_color" in str(exc), exc)


def test_config_cascade(tmp: Path) -> None:
    """Every setting comes from the deepest config.json that has it."""
    root = project.create(tmp / "cascade", "monochrome_sketch")
    style = styles.load(root / "style")

    def of(target) -> dict:
        found = project.styled(root, style, project.item(root, target).dir)
        return {key: getattr(found, key) for key in styles.CONFIG_KEYS}

    base = style.describe()["config"]
    project.add_element(root, "fox", "character", FOX)
    project.add_board(root, "plain")
    project.add_scene(root, "plain", "s", "The Fox sits.", ["fox"])
    check("no override, no config.json", of("boards/plain/s") == base and not list((root / "boards").rglob("config.json")))
    project.add_board(root, "tall", width=768, height=1376, normalization=False)
    project.add_scene(root, "tall", "a", "The Fox sits.", ["fox"])
    project.add_scene(root, "tall", "b", "The Fox under a sign that says MILL.", ["fox"], normalization=True, no_text=False)
    check("a board overrides the style", of("boards/tall/a") == {**base, "width": 768, "height": 1376, "normalization": False})
    check("a scene overrides its board, setting by setting",
          of("boards/tall/b") == {**base, "width": 768, "height": 1376, "no_text": False}, of("boards/tall/b"))
    project.add_scene(root, "tall", "b", "The Fox under a sign that says MILL.", ["fox"], bg_removal=True)
    check("writing a scene again keeps its other overrides", of("boards/tall/b")["no_text"] is False
          and of("boards/tall/b")["bg_removal"] is True)
    (root / "elements" / "fox" / "config.json").write_text('{"bg_removal": true}')
    check("an element overrides the style", of("elements/fox") == {**base, "bg_removal": True})
    old = root / "boards" / "plain" / "size.json"
    old.write_text('{"width": 1024, "height": 1024}')
    check("a size.json of an older version still works", of("boards/plain/s") == {**base, "width": 1024, "height": 1024})
    project.add_board(root, "plain", no_text=False)
    check("and moves to config.json on the next write", not old.exists()
          and of("boards/plain/s") == {**base, "width": 1024, "height": 1024, "no_text": False})

    shades = iter((200, 180, 160))  # three different drawings: the same one is cut out only once
    imagegen.generate = lambda *args: (png(next(shades), (768, 1376) if args[2] == "9:16" else (1376, 768)), 0.04)
    imagegen.post, cut_out.calls = cut_out, []
    draw.draw(root, "elements/fox", 1)
    for name in "ab":
        draw.draw(root, f"boards/tall/{name}", 1)
    a, b = (project.item(root, f"boards/tall/{name}") for name in "ab")
    seen = [(Image.open(i.image).size, project.read_tags(i.image)["normalized"], project.read_tags(i.image)["bg_removed"])
            for i in (a, b)]
    check("draws use the item's settings", seen == [((768, 1376), "0", "0"), ((768, 1376), "1", "1")], seen)
    texts = [request.build(root, style, i).text for i in (a, b)]
    check("the no-text rule follows the item", request.RULES in texts[0] and request.RULES not in texts[1])
    check("so does the warning about text", not prompts.warnings(root, b), prompts.warnings(root, b))

    def state(target) -> str:
        return {i["target"]: i["state"] for i in quality.status(root)["items"]}[target]

    project.add_board(root, "tall", bg_removal=True)
    check("a post-processing change makes nothing stale", state(a.target) == "unscored", state(a.target))
    first, again = (draw.restore(root, a.target, 2)[0]["cost"] for _ in range(2))  # draw 1 is the fox
    check("restoring applies it, paid for once", project.read_tags(a.image)["bg_removed"] == "1"
          and (first, again) == (0.01, 0.0), (first, again))
    project.add_board(root, "tall", width=1024, height=1024)
    check("a size change makes its scenes stale", (state(a.target), state("elements/fox")) == ("stale", "unscored"))
    try:
        project.add_board(root, "tall", width=640)
        check("width without height is refused", False)
    except ValueError:
        check("width without height is refused", True)


def test_config_overrides(tmp: Path) -> None:
    """The model, the references and the gate can be overridden too, not only the output."""
    root = project.create(tmp / "overrides", "monochrome_sketch")
    style = styles.load(root / "style")
    fox = project.add_element(root, "fox", "character", FOX)
    Image.new("RGB", (1376, 768), "gray").save(fox.image)
    add = lambda name, **config: project.add_scene(root, "b", name, "The Fox sits.", ["fox"], **config)
    project.add_board(root, "b", quality_rules={"scene_thresholds": {"style": 95}, "scene_attempts": 2})
    plain, loose = add("plain"), add("loose", quality_rules={"scene_thresholds": {"scene": None, "technical": 50}})
    file = root / "boards" / "b" / "config.json"
    check("only what is given is stored", json.loads(file.read_text()) == {
        "scene_thresholds": {"style": 95}, "scene_attempts": 2}, file.read_text())
    bars = lambda it: {name: c["threshold"] for name, c in quality.criteria(root, project.styled(root, style, it.dir), it).items()}
    check("thresholds are overridden one by one", bars(plain) == {"style": 95, "elements": 80, "technical": 70, "scene": 80}
          and bars(loose) == {"style": 95, "elements": 80, "technical": 50}, (bars(plain), bars(loose)))

    calls = []
    imagegen.generate = lambda *args: calls.append(args) or (png(len(calls)), 0.04)
    result, _ = draw.draw(root, plain.target, 1)
    check("a draw reports the overridden gate", result["attempt_limit"] == 2
          and result["qc"]["criteria"]["style"]["threshold"] == 95, result)
    out = quality.check(root, plain.target, 1, {"style": score(94, "minor")})
    check("the gate uses the board's threshold", not out["accept"] and out["attempt_limit"] == 2 and "stop" not in out, out)
    draw.draw(root, plain.target, 2)
    check("and its attempt limit", quality.check(root, plain.target, 2, {"style": score(94, "minor")}).get("stop") is True)
    draw.draw(root, loose.target, 1)
    out = quality.check(root, loose.target, 1, {"style": score(96), "elements": score(96), "technical": score(60, "major")})
    check("a criterion a scene sets to null is not asked for", out["accept"], out)

    state = lambda it: {i["target"]: i["state"] for i in quality.status(root)["items"]}[it.target]
    every = {"scene_thresholds": dict.fromkeys(("style", "elements", "technical", "scene"))}
    unscored = add("unscored", quality_rules=every)
    draw.draw(root, unscored.target, 1)
    check("status uses the item's thresholds", (state(unscored), state(plain), state(loose)) == ("ok", "rejected", "ok"),
          (state(unscored), state(plain), state(loose)))
    project.add_board(root, "b", quality_rules={"reference_attempts": 4})
    check("a change of the gate makes nothing stale, and keeps the other overrides", state(plain) == "rejected"
          and bars(plain)["style"] == 95)

    banana = "google/gemini-nano-banana-3"
    ok, why = raises(lambda: add("other", model=banana), "cannot draw 1376x768", "1344x756")
    check("a model that lacks the size is refused, and nothing written", ok and not (root / "boards/b/other").exists(), why)
    other = add("other", model=banana, width=1344, height=756)
    draw.draw(root, other.target, 1)
    draw.draw(root, plain.target, 3)
    check("one scene can use another model", [c[0] for c in calls[-2:]] == [banana, "google/gemini-3-pro-image"])
    ok, why = raises(lambda: add("gpt", model="openai/gpt-5.4-image-2"), "needs quality")
    check("an OpenAI model needs a quality there too", ok, why)
    ok, why = raises(lambda: add("bad", quality_rules={"width": 5}), "quality_rules has unknown keys")
    check("quality_rules takes only thresholds and attempts", ok, why)

    before = request.build(root, style, plain)
    (plain.dir / "config.json").write_text('{"reference_order": ["character", "style", "background", "sketch"]}')
    after = request.build(root, style, plain)
    check("an item can order its references", [t for t, _ in after.images] == [t for t, _ in reversed(before.images)]
          and state(plain) == "stale", after.images)
    (plain.dir / "config.json").write_text('{"max_reference_images": 1}')
    ok, why = raises(lambda: request.build(root, style, plain), "config.json allows 1")
    check("and cap them", ok, why)
    (plain.dir / "config.json").write_text('{"max_reference_images": 20}')
    real, sizes._MAX_REFERENCES = sizes._MAX_REFERENCES, {project.styled(root, style, plain.dir).model: 1}
    ok, why = raises(lambda: request.build(root, style, plain), "takes at most 1", "Too many reference images")
    sizes._MAX_REFERENCES = real
    check("but never over what the model takes", ok, why)
    (plain.dir / "config.json").write_text('{"nonsense": 1}')
    check("a broken config.json does not break the status of the others", (state(plain), state(loose)) == ("stale", "ok"))


def test_warnings(root: Path) -> None:
    project.add_element(root, "fox", "character", FOX)
    project.add_element(root, "fox_winter", "character", "A fox with a thick coat.")
    project.add_element(root, "old_mill", "background", "A stone mill.")
    project.add_board(root, "b")

    def of(text, *names):
        return prompts.warnings(root, project.add_scene(root, "b", "s", text, list(names)))

    clean = "The Fox sits by the wheel of the Old mill at dusk, looking up."
    check("a clean scene has no warnings", of(clean, "fox", "old_mill") == [], of(clean, "fox", "old_mill"))
    for what, text, names, word in (
        ("listed, not named", "The Fox sits.", ("fox", "old_mill"), "old_mill"),
        ("named, not listed", "The Fox sits by the Old mill.", ("fox",), "Old mill"),
        ("Fox winter is not Fox", "Fox winter runs.", ("fox", "fox_winter"), "never says 'Fox'"),
        ("style words", "The Fox sits, pencil drawing.", ("fox",), "pencil drawing"),
        ("colour in a monochrome style", "The Fox by a red door.", ("fox",), "red"),
        ("text", "The Fox under a sign that says MILL.", ("fox",), "text"),
    ):
        found = of(text, *names)
        check(f"warns: {what}", len(found) == 1 and word in found[0], found)
    check("no false alarm for a longer name", of("Fox winter runs.", "fox_winter") == [], of("Fox winter runs.", "fox_winter"))


def test_drawing(root: Path) -> None:
    calls = []

    def generate(model, parts, ratio, seed, quality=None, weak_color="white", image_size=None):
        calls.append(seed)
        time.sleep(0.6)
        return png(40 * len(calls)), 0.04

    imagegen.generate = generate
    style = styles.load(root / "style")
    fox = project.item(root, "elements/fox")
    check("request text unchanged", request.build(root, style, fox).input_hash == FOX_HASH,
          request.build(root, style, fox).input_hash)

    results = []
    threads = [threading.Thread(target=lambda: results.append(draw.draw(root, fox.target, 1)[0])) for _ in range(3)]
    [t.start() for t in threads], [t.join() for t in threads]
    check("three calls at once pay once", len(calls) == 1 and sorted(r["cached"] for r in results) == [False, True, True],
          (calls, results))
    check("a draw says what to judge", results[0]["qc"]["criteria"]["technical"]["judge"].startswith("Judge only"))

    quality.check(root, fox.target, 1, {"style": score(55, "major")})
    edited, edited_png = draw.draw(root, fox.target, 2, "Shorten the tail.")
    paid = len(calls)
    again, again_png = draw.draw(root, fox.target, 2, "Shorten the tail.")
    check("repeating an edit does not edit twice", len(calls) == paid and again_png == edited_png and again["cached"])
    out = quality.check(root, fox.target, 2, {"description": score(88, "minor")})
    check("a failed check says what to do next", "edit" in out["next"], out)
    draw.draw(root, fox.target, 3)
    file = root / "style" / "config.json"
    rules = json.loads(file.read_text())
    file.write_text(json.dumps({**rules, "reference_attempts": 3}))
    out = quality.check(root, fox.target, 3, {"technical": score(10, "critical")})
    check("stop names the best draw, here an edit", out.get("stop") and out["best_seed"] == 2, out)
    paid = len(calls)
    restored, restored_png = draw.restore(root, fox.target, out["best_draw"])
    check("restoring an edit is free and exact", len(calls) == paid and restored_png == edited_png
          and fox.image.read_bytes() == edited_png)
    state = {i["target"]: i["state"] for i in quality.status(root)["items"]}[fox.target]
    check("the restored image keeps its verdict", state == "rejected", state)
    project.add_element(root, "fox", "character", "A stout fox.")
    check("restoring over a changed prompt says so", "note" in draw.restore(root, fox.target, out["best_draw"])[0])
    try:
        draw.restore(root, fox.target, 999)
        check("an unknown draw is refused", False)
    except ValueError:
        check("an unknown draw is refused", True)


def test_old_database(tmp: Path) -> None:
    """A project scored by 0.2.0, whose scores table has no draw column."""
    root = project.create(tmp / "old", "monochrome_sketch")
    project.add_element(root, "fox", "character", FOX)
    draw.draw(root, "elements/fox", 1)
    with Store(root) as db:
        db.db.executescript("DROP TABLE scores; CREATE TABLE scores (id INTEGER PRIMARY KEY, target TEXT, seed INTEGER,"
                            " input_hash TEXT, scores TEXT, accepted INTEGER, time REAL);")
        db.db.execute("INSERT INTO scores (target, seed, input_hash, scores, accepted, time) VALUES (?, 1, ?, ?, 0, 0)",
                      ("elements/fox", db.drawn("elements/fox", 1)["input_hash"], '{"style": {"score": 60}}'))
    file = root / "style" / "config.json"
    file.write_text(json.dumps({**json.loads(file.read_text()), "reference_attempts": 2}))
    draw.draw(root, "elements/fox", 2)
    out = quality.check(root, "elements/fox", 2, {"style": score(10, "critical")})
    check("scores of an older version still work", out.get("best_seed") == 1 and out["best_draw"] == 1, out)


def test_image_call() -> None:
    """The request body: only Google's and OpenAI's chat models may be asked for text too."""
    sent = []
    url = "data:image/png;base64," + base64.b64encode(png(200)).decode("ascii")

    def answer(url_: str, body: dict, timeout: float = 300.0) -> dict:
        sent.append(body)
        return {"choices": [{"message": {"images": [{"image_url": {"url": url}}]}}], "usage": {"cost": 0.04}}

    real, imagegen.post = imagegen.post, answer
    try:
        for model, expected in (("google/gemini-3-pro-image", ["image", "text"]), ("openai/gpt-5.4-image-2", ["image", "text"]),
                                ("bytedance-seed/seedream-5-0-flash", ["image"]), ("black-forest-labs/flux.2-pro", ["image"]),
                                ("sourceful/riverflow-v2.5-pro", ["image"])):
            raw, cost = imagegen.generate(model, ["A fox."], "16:9", 1, "low")
            check(f"modalities of {model}", sent[-1]["modalities"] == expected and cost == 0.04 and raw == png(200), sent[-1])
            check(f"quality only for OpenAI: {model}", ("quality" in sent[-1]["image_config"]) == model.startswith("openai/"), sent[-1])
    finally:
        imagegen.post = real


def test_big_requests(tmp: Path) -> None:
    """A refused request with large references is sent once more with compact copies; the files stay as they are."""
    rng = np.random.default_rng(1)
    paths = []
    for n in range(3):
        paths.append(tmp / f"noise{n}.png")
        Image.fromarray(rng.integers(0, 256, (1100, 1400, 3), np.uint8)).save(paths[-1])
    before = [p.read_bytes() for p in paths]
    parts = [x for p in paths for x in ("A reference", p)] + ["Draw a fox."]
    sent, answers = [], []
    drawn = {"choices": [{"message": {"images": [{"image_url": {"url": "data:image/png;base64," + base64.b64encode(png(9)).decode()}}]}}]}

    def answer(url, body, timeout=300.0):
        urls = [p["image_url"]["url"] for p in body["messages"][0]["content"] if p["type"] == "image_url"]
        sent.append([base64.b64decode(u.split(",", 1)[1]) for u in urls])
        status = answers.pop(0)
        if status:
            raise imagegen.ImageGenError(f"failed ({status})", blocked=status in imagegen._BLOCK_STATUSES, status=status)
        return drawn

    def call(statuses, what=parts):
        sent.clear()
        answers[:] = statuses
        try:
            return imagegen.generate("bytedance-seed/seedream-5-0-flash", what, "16:9", 1)[0]
        except imagegen.ImageGenError as exc:
            return exc

    real, imagegen.post = imagegen.post, answer
    try:
        check("a large request goes out as it is", call([None]) == png(9) and sent == [before])
        for status in (400, 413):
            ok = call([status, None]) == png(9)
            check(f"after a {status} it is sent again, compact", ok and len(sent) == 2 and sent[0] == before
                  and sum(map(len, sent[1])) <= imagegen.COMPACT_BYTES, [sum(map(len, s)) for s in sent])
        first = sent[1]
        call([413, None])
        check("the compact copies are always the same", sent[1] == first)
        check("and the files are untouched", [p.read_bytes() for p in paths] == before)
        exc = call([400, 400])
        check("a refusal of the compact request is blocked", len(sent) == 2 and exc.blocked)
        exc = call([413, 413])
        check("still too big is an error that says what to do", not exc.blocked and "Too many reference images" in str(exc), exc)
        check("no second try for credit or a flagged prompt",
              all(isinstance(call([s]), imagegen.ImageGenError) and len(sent) == 1 for s in (402, 403)))
        small = tmp / "small.png"
        small.write_bytes(png(50))
        check("nor for a small request", call([400], ["A reference", small, "Draw."]).blocked and len(sent) == 1)
    finally:
        imagegen.post = real
    guide = guides.read("reference")
    check("the guide has the section the errors name", "Too many reference images" in guide)


def raises(call, *words: str) -> tuple[bool, str]:
    """Whether `call` raises a ValueError whose message has all of `words`."""
    try:
        call()
    except ValueError as exc:
        return all(word in str(exc) for word in words), str(exc)
    return False, "no error"


def test_sizes(tmp: Path) -> None:
    """An image has the size the model draws: nothing is resized, and another size is refused for free."""
    documented = {tuple(map(int, s.split("x"))) for s in re.findall(r"\b\d{3,5}x\d{3,5}\b", (REPO / "MODELS.md").read_text(encoding="utf-8"))}
    text = (REPO / "MODELS.md").read_text(encoding="utf-8")
    for model in sizes._MODELS:
        known = sizes.of(model)
        check(f"MODELS.md has {model} and its sizes", model.split("/")[1] in text and set(known) <= documented, set(known) - documented)
        shapes = [abs(w / h - eval(n.aspect_ratio.replace(":", "/"))) < 0.05 for (w, h), n in known.items()]
        check(f"the sizes of {model} fit their ratios", all(shapes) and len(known) % 10 == 0, known)
    listed = {m: int(n) for m, n in re.findall(r"^\| `([\w.-]+/[\w.-]+)` \| (?:\d+ \()?(\d+)", text, re.M)}
    ours = {m: sizes.max_references(m) for m in sizes.MODELS}
    check("MODELS.md has the reference limits", listed == ours, set(listed.items()) ^ set(ours.items()))
    check("MODELS.md has no other size", documented == {s for m in sizes._MODELS for s in sizes.of(m)},
          documented - {s for m in sizes._MODELS for s in sizes.of(m)})
    guide = guides.read("style-creation")
    default = styles.DEFAULTS["model"]
    pixels = lambda text: {tuple(map(int, s.split("x"))) for s in re.findall(r"\b\d{3,5}x\d{3,5}\b", text)}
    main, other = guide.split("## When the size you want is not supported")
    other = other.split("\n## ")[0]
    shown = pixels(main)
    check("the style guide names the default model", f"Use `{default}` by default" in guide, default)
    for line in other.splitlines():
        named = [m for m in re.findall(r"`([\w.-]+/[\w.-]+)`", line)]
        if named:
            check(f"the style guide is right about {line.strip()[:50]}", all(m in sizes.MODELS for m in named)
                  and (not pixels(line) or len(named) == 1 and pixels(line) <= set(sizes.of(named[0]))), line)
        if "`bg_removal`" in line:
            check("those sizes can lose their background", all(w * h <= background.MAX_PIXELS for w, h in pixels(line)), line)
    check("the style guide shows its sizes", shown == {s for s in sizes.of(default) if s[0] >= s[1]}, shown)
    banana = "google/gemini-nano-banana-3"
    check("the default tier is not named", sizes.native(banana, 1344, 756) == ("16:9", None))
    check("a larger size names its tier", sizes.native(banana, 1530, 2720) == ("9:16", "2K"))
    for name, path in styles.bundled().items():
        s = styles.load(path)
        ok, why = True, ""
        try:
            sizes.native(s.model, s.width, s.height)
        except ValueError as exc:
            ok, why = False, exc
        check(f"{name} has a size its model can draw", ok, why)

    reference = config.STYLES_DIR / "soviet_poster" / "reference.png"

    def make(width, height, model=banana, **more):
        return lambda: styles.write(tmp / "sized", "Flat shapes.", width, height, model, None, reference, **more)

    ok, why = raises(make(1280, 720), "cannot draw 1280x720", "1344x756")
    check("create_style refuses a size the model lacks, and names the nearest", ok and not (tmp / "sized").exists(), why)
    ok, why = raises(make(1376, 768, "openai/gpt-image-2"), "cannot draw with openai/gpt-image-2", banana)
    check("and a model that is not supported", ok, why)
    ok, why = raises(make(10880, 6120, bg_removal=True), "megapixels")
    check("and a size whose background cannot be removed", ok, why)

    make(2720, 1530)()
    root = project.create(tmp / "sized_book", tmp / "sized")
    fox = project.add_element(root, "fox", "character", FOX)
    drawn, got = Image.effect_noise((2720, 1530), 60).convert("RGB"), []
    raw = io.BytesIO()
    drawn.save(raw, "PNG")
    imagegen.generate = lambda *args: got.append(args) or (raw.getvalue(), 0.05)
    result, _ = draw.draw(root, fox.target, 1)
    check("a draw asks for the ratio and the tier", (got[0][2], got[0][6]) == ("16:9", "2K"), got[0][2:])
    check("and saves the pixels the model drew", Image.open(fox.image).convert("RGB").tobytes() == drawn.tobytes()
          and "size_note" not in result, result)
    ok, why = raises(lambda: project.add_board(root, "b", width=1080, height=1920), "cannot draw 1080x1920", "756x1344")
    check("a board refuses a size the model lacks", ok and not (root / "boards" / "b" / "config.json").exists(), why)
    (fox.dir / "config.json").write_text('{"width": 1280, "height": 720}')
    ok, why = raises(lambda: draw.draw(root, fox.target, 2), "cannot draw 1280x720", "config.json")
    check("a draw at a size of an older project is refused before paying", ok and len(got) == 1, why)
    (fox.dir / "config.json").write_text('{"width": 1344, "height": 756}')
    result, _ = draw.draw(root, fox.target, 3)
    check("another size than asked is kept as drawn, and said", Image.open(fox.image).size == (2720, 1530)
          and "2720x1530" in result.get("size_note", ""), result)


def main() -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        tmp = Path(folder)
        test_guides()
        test_bands()
        test_plugin()
        test_tools()
        test_image_call()
        test_big_requests(tmp)
        test_key(tmp)
        test_style_copy(tmp)
        check("ready-made style by name", styles.find("monochrome_sketch") == config.STYLES_DIR / "monochrome_sketch")
        root = project.create(tmp / "book", "monochrome_sketch")
        test_warnings(root)
        test_drawing(root)
        test_old_database(tmp)
        test_normalization(tmp)
        test_monochrome(tmp)
        test_bg_removal(tmp)
        test_removal_then_normalization(tmp)
        test_backdrops(tmp)
        test_config_cascade(tmp)
        test_config_overrides(tmp)
        test_sizes(tmp)
    print(f"\n{len(failed)} failed" if failed else "\nall passed")
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
