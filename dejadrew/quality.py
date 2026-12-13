"""The deterministic quality gate, project status and draw history.

The agent scores each image with the templates in `dejadrew://guide/quality`.
This module only checks those scores against `style/quality.json`.

Criteria per item kind, scored in the order style, elements, technical, scene:
    scene     style, elements (if it has any), technical, scene
    element   style, elements (its image against its own prompt.md, at the
              stricter `portrait_threshold`), technical
    key art   style (against style/reference.png), technical, scene
"""

from __future__ import annotations

import json
from pathlib import Path

from . import project, request
from . import style as styles
from .store import Store, geometric_mean

_APPLIES = {
    "scene": ("style", "elements", "technical", "scene"),
    "character": ("style", "elements", "technical"),
    "background": ("style", "elements", "technical"),
    "key_art": ("style", "technical", "scene"),
}


def criteria(root: Path, style: styles.Style, it: project.Item) -> dict[str, dict]:
    """The criteria to score for `it`, in scoring order, each with its threshold and what to compare against."""
    out: dict[str, dict] = {}
    element = it.kind in project.ELEMENT_TYPES
    for name in _APPLIES[it.kind]:
        threshold = style.thresholds.get(name)
        if threshold is None:
            continue
        if name == "style":
            against = [str(request.style_image(root, style, it))]
        elif name == "elements" and element:
            threshold = styles.portrait_threshold(threshold)
            against = [str(it.prompt_file)]
        elif name == "elements":
            against = [str(root / "elements" / n / "image.png") for n in it.elements()]
            if not against:
                continue
        elif name == "scene":
            against = [str(it.prompt_file)]
        else:
            against = []
        out[name] = {"threshold": threshold, "against": against}
    return out


def check(project_path: str | Path, target: str, seed: int, scores: dict) -> dict:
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
        score = value.get("score") if isinstance(value, dict) else None
        if isinstance(score, bool) or not isinstance(score, int) or not 0 <= score <= 100:
            raise ValueError(f"{name}.score must be an integer from 0 to 100")
        clean[name] = {"score": score, "reason": str(value.get("reason") or "")}
    failed = [n for n in wanted if n in clean and clean[n]["score"] < wanted[n]["threshold"]]
    missing = [n for n in wanted if n not in clean]
    if missing and not failed:
        raise ValueError(f"Score {', '.join(missing)} too: every criterion must pass to accept.")
    accept = not failed
    limit = style.element_attempts if it.kind in project.ELEMENT_TYPES else style.attempts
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
