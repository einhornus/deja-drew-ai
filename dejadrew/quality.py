"""The deterministic quality gate, project status and draw history.

The agent scores each image with the templates in the `quality` guide (rules/quality.md).
This module only checks those scores against the thresholds in config.json (the style's, or
those a board or an item overrides).

Criteria per item kind, scored in the order style, elements, technical, scene,
each against its threshold in the set named:
    scene     style (against the key art once drawn), elements    scene_thresholds
              (if it has any), technical, scene
    element   style, description (its image against its own       reference_thresholds
              prompt.md), technical
    key art   style, elements, technical, scene                   reference_thresholds

Elements and key art are reference items: every scene is drawn from them, so
they take the stricter set. Their style is scored against style/reference.png.

Each criterion is scored as a `CriterionScore`: reasoning, then deviations,
then the score, in that order, so the score follows from the reasoning and
not the other way round. The score must lie in the band its deviations set
(`band`), which keeps every agent on one scale.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import backdrop, guides, project, request
from . import style as styles
from .store import Store, geometric_mean

FIELD_ORDER = ("reasoning", "deviations", "score")
MIN_REASONING_WORDS = 10


# The shared scale of every criterion, as in the quality guide: the first row that applies
# sets the band. (severity, how many at least, lowest score, highest score, in words)
BANDS = (
    ("critical", 1, 0, 24, "any critical"),
    ("major", 2, 25, 49, "2 or more major"),
    ("major", 1, 50, 69, "1 major"),
    ("minor", 3, 70, 84, "3 or more minor"),
    ("minor", 1, 85, 94, "1-2 minor"),
    ("minor", 0, 95, 100, "no deviations"),
)
_SCALE = "; ".join(f"{words} {lo}-{hi}" for *_, lo, hi, words in reversed(BANDS))


class Deviation(BaseModel):
    """One way the image departs from what the criterion asks, with its severity."""

    model_config = ConfigDict(extra="forbid")
    severity: Literal["minor", "major", "critical"] = Field(
        description="As the criterion's severity table in get_guide(\"quality\") defines it.")
    what: str = Field(description="The deviation, concretely: where it is and what is wrong.")


class CriterionScore(BaseModel):
    """The score of one criterion. Write the fields in this order: reasoning, deviations, score."""

    model_config = ConfigDict(extra="forbid")
    reasoning: str = Field(description="Written first: what you see, walked through the criterion's checklist.")
    deviations: list[Deviation] = Field(description="Written second: every deviation the reasoning found. "
                                        "[] only when there is none at all: whatever would keep the score under 95 goes here.")
    score: int = Field(ge=0, le=100, description=f"Written last, inside the band the deviations set: {_SCALE}.")

    @model_validator(mode="before")
    @classmethod
    def _reasoning_first(cls, raw):
        """Refuse a score written before its reasoning: the reasoning must drive the score."""
        if isinstance(raw, dict):
            seen = [k for k in raw if k in FIELD_ORDER]
            if seen != [k for k in FIELD_ORDER if k in seen]:
                raise ValueError("write reasoning first, then deviations, then score, in that order: "
                                 "decide the score from the reasoning, never justify a score afterwards")
        return raw

    @model_validator(mode="after")
    def _in_band(self):
        if len(self.reasoning.split()) < MIN_REASONING_WORDS:
            raise ValueError(f"reasoning must walk the criterion's checklist (at least {MIN_REASONING_WORDS} words)")
        lo, hi = band(self.deviations)
        if not lo <= self.score <= hi:
            raise ValueError(f"score {self.score} is outside the {lo}-{hi} band its deviations set "
                             f"({_band_name(self.deviations)}); see get_guide(\"quality\")")
        return self


def _counts(deviations: list[Deviation]) -> dict[str, int]:
    return {s: sum(d.severity == s for d in deviations) for s in ("minor", "major", "critical")}


def band(deviations: list[Deviation]) -> tuple[int, int]:
    """The score range the deviations allow."""
    c = _counts(deviations)
    return next((lo, hi) for severity, least, lo, hi, _ in BANDS if c[severity] >= least)


def _band_name(deviations: list[Deviation]) -> str:
    c = _counts(deviations)
    parts = [f"{n} {s}" for s, n in c.items() if n]
    return ", ".join(parts) or "no deviations"


_APPLIES = {
    "scene": ("style", "elements", "technical", "scene"),
    "character": ("style", "description", "technical"),
    "background": ("style", "description", "technical"),
    "key_art": ("style", "elements", "technical", "scene"),
}


def criteria(root: Path, style: styles.Style, it: project.Item) -> dict[str, dict]:
    """The criteria to score for `it`, in scoring order, each with its threshold and what to compare against."""
    out: dict[str, dict] = {}
    thresholds = style.thresholds(it.kind)
    for name in _APPLIES[it.kind]:
        threshold = thresholds.get(name)
        if threshold is None:
            continue
        if name == "style":
            against = [str(request.style_image(root, style, it))]
        elif name == "elements":
            against = [str(root / "elements" / n / "image.png") for n in it.elements()]
            if not against:
                continue
        elif name in ("description", "scene"):
            against = [str(it.prompt_file)]
        else:
            against = []
        out[name] = {"threshold": threshold, "against": against}
    return out


def brief(root: Path, style: styles.Style, it: project.Item) -> dict:
    """What a draw returns about scoring: the criteria, each with what to judge, and how to go about it."""
    found = criteria(root, style, it)
    if not found:
        return {"criteria": {}}
    files = {Path(p) for value in found.values() for p in value["against"] if p.endswith(".png")}
    see_through = any(p.is_file() and backdrop.see_through(p) for p in files)
    return {
        "how": "Score with get_guide(\"quality\"): read it now if its severity tables are not in view. Open the files "
               "in `against`. Take the criteria in the order listed. For each, walk its checklist in the guide and "
               "describe what you see in the image and in those files, list every deviation, and only then pick "
               "a score inside the band the deviations set. Stop at the first criterion under its threshold, "
               "then call check_quality."
               + (" Some of those files are transparent: open the images with view_image." if see_through else ""),
        "criteria": {name: {**value, "judge": guides.judge(name)} for name, value in found.items()},
    }


def _advice(scores: dict[str, dict], failed: list[str]) -> str:
    """What to try next, from "After the gate" in the quality guide."""
    severities = [d["severity"] for n in failed for d in scores[n]["deviations"]]
    if "critical" in severities or {"style", "scene"} & set(failed):
        fix = "This is a broad miss: draw again with a new seed, or reword the prompt first."
    else:
        fix = "If the deviations are local, edit the image; if not, draw again or reword the prompt first."
    return fix + " Use a seed this item has not used yet, for an edit too."


def check(project_path: str | Path, target: str, seed: int, scores: dict[str, CriterionScore]) -> dict:
    """Store the agent's `scores` for `target` at `seed` and apply the gate.

    Returns `accept`, `failed`, the attempts in the current round and the
    limit; once the limit is reached without an accept, also `stop` and
    `best_draw` and `best_seed` (highest geometric mean of the round).
    """
    root = project.root(project_path)
    it = project.item(root, target)
    style = project.styled(root, styles.load(root / "style"), it.dir)
    wanted = criteria(root, style, it)
    clean: dict[str, dict] = {}
    for name, value in (scores or {}).items():
        if name not in wanted:
            raise ValueError(f"{name} is not scored for {it.target}. Criteria: {', '.join(wanted) or 'none'}")
        if not isinstance(value, CriterionScore):
            value = CriterionScore.model_validate(value)  # direct callers; the tool has validated already
        clean[name] = value.model_dump()
    failed = [n for n in wanted if n in clean and clean[n]["score"] < wanted[n]["threshold"]]
    missing = [n for n in wanted if n not in clean]
    if missing and not failed:
        raise ValueError(f"Score {', '.join(missing)} too: every criterion must pass to accept.")
    accept = not failed
    limit = style.attempt_limit(it.kind)
    with Store(root) as db:
        drawn = db.drawn(it.target, seed)
        if drawn is None:
            raise ValueError(f"{it.target} was never drawn at seed {seed}.")
        db.put_scores(it.target, seed, drawn["input_hash"], clean, accept, drawn["id"])
        attempts = db.round(it.target)
        best = max(attempts, key=lambda r: geometric_mean(json.loads(r["scores"])))
        # Scores stored before the draw column existed: the latest draw they can belong to.
        best_draw = best["draw"] or (db.drawn(it.target, best["seed"], best["input_hash"]) or {"id": None})["id"]
    out = {"status": "ok", "accept": accept, "failed": failed, "attempts": len(attempts), "attempt_limit": limit}
    if not accept and len(attempts) >= limit:
        out.update(stop=True, best_draw=best_draw, best_seed=best["seed"], best_input_hash=best["input_hash"],
                   best_scores=json.loads(best["scores"]),
                   next="Attempt limit reached: call restore_image with best_draw (free), then tell the user what is "
                        "still wrong with it.")
        if best["input_hash"] != drawn["input_hash"]:
            out["note"] = ("best_draw was drawn from other inputs: set the prompt get_history shows for it too, "
                           "or the restored image shows as stale.")
    elif not accept:
        out["next"] = _advice(clean, failed)
    return out


def status(project_path: str | Path) -> dict:
    """Every item's state and the project spend, for `get_status`."""
    root = project.root(project_path)
    style = styles.load(root / "style")
    rows, counts = [], {}
    with Store(root) as db:
        for it in project.items(root):
            state = _state(root, style, it, db)
            counts[state] = counts.get(state, 0) + 1
            rows.append({"target": it.target, "type": it.kind, "state": state})
        spend = db.spend()
    return {"status": "ok", "project": str(root), "counts": counts, "items": rows, "spend": spend}


def _state(root: Path, style: styles.Style, it: project.Item, db: Store) -> str:
    """One of missing, blocked, stale, unscored, rejected or ok."""
    if not it.image.is_file():
        last = db.last_draw(it.target)
        return "blocked" if last is not None and last["status"] == "blocked" else "missing"
    tags = project.read_tags(it.image)
    try:
        style = project.styled(root, style, it.dir)
    except (ValueError, OSError):  # a broken config.json: nothing can be drawn or scored until it is fixed
        return "stale"
    try:
        current = request.build(root, style, it).input_hash
    except (ValueError, OSError):
        current = None
    if "input_hash" in tags and tags["input_hash"] != current:
        return "stale"
    if not criteria(root, style, it):
        return "ok"
    seed = tags.get("seed")
    row = db.score(it.target, int(seed), tags["input_hash"]) if seed and "input_hash" in tags else None
    if row is None:
        return "unscored"
    return "ok" if row["accepted"] else "rejected"


def history(project_path: str | Path, target: str) -> dict:
    """Every draw of `target`, oldest first, with its scores, for `get_history`."""
    root = project.root(project_path)
    it = project.item(root, target)
    with Store(root) as db:
        scored = {(r["seed"], r["input_hash"]): r for r in db.scores(it.target)}
        draws = []
        for d in db.draws(it.target):
            s = scored.get((d["seed"], d["input_hash"]))
            draws.append({
                "draw": d["id"],
                "seed": d["seed"],
                "kind": d["kind"],
                "time": d["time"],
                "status": d["status"],
                "input_hash": d["input_hash"],
                "prompt": d["prompt"],
                "instruction": d["instruction"],
                "cost": d["cost"],
                "cached": bool(d["cached"]),
                "message": d["message"],
                "scores": json.loads(s["scores"]) if s else None,
                "accepted": bool(s["accepted"]) if s else None,
            })
    current = project.read_tags(it.image) if it.image.is_file() else {}
    return {"status": "ok", "target": it.target, "current_seed": current.get("seed"), "draws": draws}
