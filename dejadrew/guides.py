"""The agent guides, rules/<name>.md: the only place the drawing rules are written."""

from __future__ import annotations

import functools
import re

from .config import RULES_DIR

GUIDES = {
    "project": "How a project works: order of work, the quality loop, key rules. Read first.",
    "prompting": "Rules for key art, element and scene prompts, boards and refusals. Read before the first prompt.",
    "quality": "The scoring rubric, one per criterion, and the shape check_quality expects. Read before the first score.",
    "style-creation": "How to build a style: find references, write it, redraw the reference, improve it in a loop.",
    "reference": "Folder layout, cache and rollback, status meanings, common tasks.",
}


@functools.lru_cache(maxsize=None)
def read(name: str) -> str:
    """The text of one guide."""
    if name not in GUIDES:
        raise ValueError(f"No guide {name!r}. Guides: {', '.join(GUIDES)}")
    return (RULES_DIR / f"{name}.md").read_text(encoding="utf-8")


def judge(criterion: str) -> str:
    """The "Judge only ..." paragraph of a criterion's section in the quality guide ("" if it has none)."""
    section = re.search(rf"^## {re.escape(criterion)}\b.*?(?=^## |\Z)", read("quality"), re.M | re.S)
    found = re.search(r"^Judge only .*?(?=\n\s*\n)", section.group(0), re.M | re.S) if section else None
    return " ".join(found.group(0).split()) if found else ""
