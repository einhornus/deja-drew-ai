"""Check the server offline: guides, styles, key lookup, warnings, retries, restore, scoring.

The image call is replaced by a stub, so nothing is sent or billed. Prints one line per check
and exits with 1 when any fails.

    python tests/test_offline/test.py
"""

from __future__ import annotations

import asyncio
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))

from dejadrew import config, draw, guides, imagegen, project, prompts, quality, request, server  # noqa: E402
from dejadrew import style as styles  # noqa: E402
from dejadrew.store import Store  # noqa: E402

# input_hash of the fox below in 0.2.0. It changes only when the request text or the style does,
# and then every image drawn before becomes stale.
FOX_HASH = "4a63e7e2fb043ccdf45e3cd5cbef14589e938b3752e7c62f40f3cea01962814d"
FOX = "A slender fox with a long bushy tail."

failed = []


def check(name: str, ok: bool, detail="") -> None:
    print(f"{'ok  ' if ok else 'FAIL'} {name}" + (f": {detail}" if not ok else ""))
    if not ok:
        failed.append(name)


def png(shade: int) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (1280, 720), (shade,) * 3).save(buffer, "PNG")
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
        "prompt.md", "model.json", "size.json", "normalization.json", "quality.json", "reference.png"}, names)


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

    def generate(model, parts, ratio, seed, quality=None):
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
    file = root / "style" / "quality.json"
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
    file = root / "style" / "quality.json"
    file.write_text(json.dumps({**json.loads(file.read_text()), "reference_attempts": 2}))
    draw.draw(root, "elements/fox", 2)
    out = quality.check(root, "elements/fox", 2, {"style": score(10, "critical")})
    check("scores of an older version still work", out.get("best_seed") == 1 and out["best_draw"] == 1, out)


def main() -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        tmp = Path(folder)
        test_guides()
        test_bands()
        test_plugin()
        test_tools()
        test_key(tmp)
        test_style_copy(tmp)
        check("ready-made style by name", styles.find("monochrome_sketch") == config.STYLES_DIR / "monochrome_sketch")
        root = project.create(tmp / "book", "monochrome_sketch")
        test_warnings(root)
        test_drawing(root)
        test_old_database(tmp)
    print(f"\n{len(failed)} failed" if failed else "\nall passed")
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
