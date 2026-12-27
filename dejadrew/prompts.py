"""Checks on a prompt the agent just wrote: the rules of rules/prompting.md that code can see.

They only warn. A word can be right in its place (an orange on a table, a man named Brown),
so nothing here refuses a prompt; the agent decides.
"""

from __future__ import annotations

import re
from pathlib import Path

from . import project
from . import style as styles

_STYLE = re.compile(
    r"\b(in the style of|art style|pencil (?:drawing|sketch)|graphite|water ?colou?rs?|oil painting|gouache|"
    r"line ?art|cross-hatching|hatching|cel[- ]shad(?:ed|ing)|photo-?realistic|3d render|anime|"
    r"digital (?:art|painting)|illustration)\b", re.I)
_COLOUR = re.compile(
    r"\b(red|crimson|scarlet|golden|yellow|orange|green|blue|turquoise|brown|chestnut|ginger|purple|violet|pink|"
    r"multicolou?red|colou?rful)\b", re.I)
_TEXT = re.compile(
    r"\b(speech bubbles?|captions?|captioned|lettering|inscribed|inscription|labell?ed|the words?|that (?:says|reads)|"
    r"(?:sign|banner|poster|label|title) (?:says|saying|reads|reading|with the))\b", re.I)


def _found(pattern: re.Pattern, text: str) -> str:
    """The distinct matches of `pattern`, quoted, or an empty string."""
    return ", ".join(repr(w) for w in dict.fromkeys(m.group(0).lower() for m in pattern.finditer(text)))


def warnings(root: Path, it: project.Item) -> list[str]:
    """What looks wrong in the prompt of `it`. Empty when nothing does."""
    text, out = it.prompt(), []
    if it.kind in ("scene", "key_art"):
        out += _names(root, it, text)
    if found := _found(_STYLE, text):
        out.append(f"Style words: {found}. The style is attached to every request; leave it out of the prompt.")
    try:
        style = project.styled(root, styles.load(root / "style"), it.dir)
    except (ValueError, OSError):  # a broken style or output.json is reported by the tools that need it
        return out
    if style.monochrome and (found := _found(_COLOUR, text)):
        out.append(f"Colour words: {found}. This style is monochrome: describe shape, light and dark, and texture.")
    if style.no_text and (found := _found(_TEXT, text)):
        out.append(f"Asks for text: {found}. The request forbids text in the image: describe the object without it.")
    return out


def _names(root: Path, it: project.Item, text: str) -> list[str]:
    """Listed elements the prompt does not name, and unlisted ones it does."""
    listed, out, rest = it.elements(), [], text
    # Longest first, so "Fox winter" is not also read as "Fox".
    for name in sorted(listed, key=len, reverse=True):
        named = project.display(name) in rest  # with its capital, as the reference title has it
        rest = _name(name).sub(" ", rest)
        if not named:
            out.append(f"{name} is in elements but the prompt never says {project.display(name)!r}, written like that: "
                       "name it, or take it out of elements.")
    others = [p.parent.name for p in (root / "elements").glob("*/meta.json") if p.parent.name not in listed]
    for name in sorted(others, key=len, reverse=True):
        rest, count = _name(name).subn(" ", rest)
        if count:
            out.append(f"The prompt names {project.display(name)!r}, which is not in elements: list it if it is "
                       "visible, else leave it out of the prompt.")
    return out


def _name(name: str) -> re.Pattern:
    return re.compile(rf"\b{re.escape(project.display(name))}\b", re.I)
