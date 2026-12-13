"""The deterministic quality gate, project status and draw history.

The agent scores each image with the templates in `dejadrew://guide/quality`.
This module only checks those scores against `style/quality.json`.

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

from . import project, request
from . import style as styles
from .store import Store, geometric_mean

FIELD_ORDER = ("reasoning", "deviations", "score")
MIN_REASONING_WORDS = 10


class Deviation(BaseModel):
    """One way the image departs from what the criterion asks, with its severity."""

    model_config = ConfigDict(extra="forbid")
    severity: Literal["minor", "major", "critical"] = Field(
        description="As the criterion's severity table in dejadrew://guide/quality defines it.")
    what: str = Field(description="The deviation, concretely: where it is and what is wrong.")


class CriterionScore(BaseModel):
    """The score of one criterion. Write the fields in this order: reasoning, deviations, score."""

    model_config = ConfigDict(extra="forbid")
    reasoning: str = Field(description="Written first: what you see, walked through the criterion's checklist.")
    deviations: list[Deviation] = Field(description="Written second: every deviation the reasoning found; [] if none.")
    score: int = Field(ge=0, le=100, description="Written last: within the band the deviations set.")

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
                             f"({_band_name(self.deviations)}); see dejadrew://guide/quality")
        return self


def _counts(deviations: list[Deviation]) -> dict[str, int]:
    return {s: sum(d.severity == s for d in deviations) for s in ("minor", "major", "critical")}


def band(deviations: list[Deviation]) -> tuple[int, int]:
    """The score range the deviations allow: the shared scale of every criterion."""
    c = _counts(deviations)
    if c["critical"]:
        return 0, 24
    if c["major"] >= 2:
        return 25, 49
    if c["major"]:
        return 50, 69
    if c["minor"] >= 3:
        return 70, 84
    if c["minor"]:
        return 85, 94
    return 95, 100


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


def check(project_path: str | Path, target: str, seed: int, scores: dict[str, CriterionScore]) -> dict:
    """Store the agent's `scores` for `target` at `seed` and apply the gate.

    Returns `accept`, `failed`, the attempts in the current round and the
    limit; once the limit is reached without an accept, also `stop` and
    `best_seed` (highest geometric mean of the round).
    """
    root = project.root(project_path)
    style = styles.load(root / "style")
    it = project.item(root, target)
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
        input_hash = db.drawn_hash(it.target, seed)
        if input_hash is None:
            raise ValueError(f"{it.target} was never drawn at seed {seed}.")
        db.put_scores(it.target, seed, input_hash, clean, accept)
        attempts = db.round(it.target)
    out = {"status": "ok", "accept": accept, "failed": failed, "attempts": len(attempts), "attempt_limit": limit}
    if not accept and len(attempts) >= limit:
        best = max(attempts, key=lambda r: geometric_mean(json.loads(r["scores"])))
        out.update(stop=True, best_seed=best["seed"], best_input_hash=best["input_hash"],
                   best_scores=json.loads(best["scores"]))
        if best["input_hash"] != input_hash:
            out["note"] = ("best_seed was drawn from other inputs: restore the prompt get_history shows "
                           "for it before drawing it again, or the cache will miss.")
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
