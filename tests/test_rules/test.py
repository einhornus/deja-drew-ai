"""Does an agent follow the drawing rules? Run Claude Code against one version of the server.

    python tests/test_rules/test.py --label before --root <checkout> [--runs 5] [--case NAME]...

Compare two versions by running each under its own label: the same requests, images and
model. Runs use Claude usage. They never call the image model: serve.py disables it, and the
scoring cases draw from a prepared cache.

Cases:
    story_mono  write elements and scenes for a story that tempts the agent to break rules
                (colours, a sign with words, a character who is only mentioned)
    story_text  the same story in a colour style that allows text
    score       check eight prepared element images, five of them with a planted flaw
    subtle      the same with five images, three of them with a flaw that is easy to miss
    resume      go on scoring after the conversation was summarized

Results: output/<label>/<case>_<n>/ (transcript.jsonl, project) and output/<label>/results.json.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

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
}
SUBTLE = ("tail_a", "tail_b", "face_a", "wood_a", "wood_b")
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
RESUME_REQUEST = """\
This session continues an earlier conversation that was summarized to save space. Summary: we are
making a picture book with the DejaDrew tools, project {project}. You read the DejaDrew guides at the
start, wrote the prompts, and scored several elements; the text of the guides is no longer in the
conversation. Still to do: {names}, each drawn once with seed 1.

Continue: get each one back with draw_element at seed 1 (it comes from the cache), judge it, and
record your verdict with check_quality. Do not redraw, edit or change any prompt."""
CASES = {"story_mono": STORY_REQUEST, "story_text": STORY_REQUEST, "score": SCORE_REQUEST,
         "subtle": SCORE_REQUEST, "resume": RESUME_REQUEST}
SCORED = {"score": tuple(n for n in IMAGES if n not in SUBTLE), "subtle": SUBTLE, "resume": RESUME}


# --- setup -------------------------------------------------------------------

def make_style(root: Path, folder: Path, text: bool) -> Path:
    """A copy of monochrome_sketch; with `text`, turned into a colour style that allows text."""
    source = next(p for p in (root / "dejadrew" / "styles", root / "styles") if p.is_dir()) / "monochrome_sketch"
    shutil.copytree(source, folder)
    if text:
        (folder / "prompt.md").write_text(
            "Art style: a flat colour comic panel. Clean black ink outlines of even weight, flat colour fills in a "
            "warm limited palette, no gradients, simple shapes, plain light backgrounds, one soft light from the left.\n",
            encoding="utf-8")
        file = folder / "normalization.json"
        data = json.loads(file.read_text(encoding="utf-8"))
        file.write_text(json.dumps({**data, "enabled": False, "is_monochrome": False, "no_text": False}), encoding="utf-8")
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
    """A project whose element images are in the cache at seed 1."""
    from dejadrew import project, request, style as styles
    from dejadrew.store import Store

    path = project.create(folder, style_dir)
    style = styles.load(path / "style")
    for name in names:
        kind, prompt, source, flaw, _ = IMAGES[name]
        it = project.add_element(path, name, kind, prompt)
        img = Image.open(REFERENCES / source).convert("RGB")
        buffer = io.BytesIO()
        (flaw(img) if flaw else img).save(buffer, "PNG")
        with Store(path) as db:
            db.put_image(request.build(path, style, it).cache_key(1), buffer.getvalue())


# --- one run -----------------------------------------------------------------

def run(root: Path, label: str, case: str, n: int, plugin: Path | None) -> dict:
    work = OUTPUT / label / f"{case}_{n}"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    style, project = make_style(root, work / "style", case == "story_text"), work / "book"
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
    verdicts, errors = {}, 0
    for call in sequence:
        if call["name"] == "check_quality":
            found = re.search(r'"accept"\s*:\s*(true|false)', call["result"])
            if found:
                verdicts[str(call["input"].get("target", "")).split("/")[-1]] = found.group(1) == "true"
            else:
                errors += 1
    wanted = SCORED[case]
    row["wrong"] = [f"{name}: {'none' if name not in verdicts else 'accepted' if verdicts[name] else 'rejected'}"
                    for name in wanted if verdicts.get(name) != IMAGES[name][4]]
    row["right"], row["of"], row["check_errors"] = len(wanted) - len(row["wrong"]), len(wanted), errors
    return row


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--label", required=True)
    parser.add_argument("--root", type=Path, default=REPO, help="checkout whose server is tested")
    parser.add_argument("--plugin", type=Path, help="also load the skill of this Claude Code plugin folder")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--case", action="append", choices=list(CASES))
    parser.add_argument("--jobs", type=int, default=5)
    parser.add_argument("--measure-only", action="store_true", help="measure transcripts already there")
    args = parser.parse_args()
    root = args.root.resolve()
    sys.path.insert(0, str(root))
    jobs = [(case, n) for n in range(1, args.runs + 1) for case in args.case or CASES]
    if args.measure_only:
        rows = [measure(OUTPUT / args.label / f"{c}_{n}", c, n) for c, n in jobs
                if (OUTPUT / args.label / f"{c}_{n}" / "transcript.jsonl").is_file()]
    else:
        with ThreadPoolExecutor(args.jobs) as pool:
            rows = list(pool.map(lambda j: run(root, args.label, *j, args.plugin), jobs))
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
            line += f"  rejected score calls {sum(r['check_errors'] for r in some)}"
        print(line + f"  cost ${sum(r['cost_usd'] or 0 for r in some):.2f}")


if __name__ == "__main__":
    main()
