"""`<root>/.dejadrew/cache.sqlite`: image cache, draw log, cut-outs, scores and spend.

    images  cache key -> raw model bytes
    draws   one row per draw or edit call, ok or blocked, with its cost
            (0 for a cache hit, null when OpenRouter did not report it)
    cutouts key of an image -> the same image with its background removed, and what that cost
    scores  the scores the agent gave one drawn image (`draw` is its row in draws), and whether it passed
"""

from __future__ import annotations

import contextlib
import json
import math
import os
import sqlite3
import time
from pathlib import Path

from .config import STATE_DIR

_SCHEMA = """
CREATE TABLE IF NOT EXISTS images (key TEXT PRIMARY KEY, data BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS cutouts (key TEXT PRIMARY KEY, data BLOB NOT NULL, cost REAL, time REAL);
CREATE TABLE IF NOT EXISTS draws (
    id INTEGER PRIMARY KEY, target TEXT, kind TEXT, seed INTEGER, key TEXT,
    input_hash TEXT, prompt TEXT, instruction TEXT, time REAL, cost REAL,
    cached INTEGER, status TEXT, message TEXT);
CREATE TABLE IF NOT EXISTS scores (
    id INTEGER PRIMARY KEY, target TEXT, seed INTEGER, input_hash TEXT,
    scores TEXT, accepted INTEGER, time REAL, draw INTEGER);
"""


if os.name == "nt":
    import msvcrt

    def _try_lock(file) -> None:
        file.seek(0)
        msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)

    def _unlock(file) -> None:
        file.seek(0)
        msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)
else:
    import fcntl

    def _try_lock(file) -> None:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _unlock(file) -> None:
        fcntl.flock(file, fcntl.LOCK_UN)


def geometric_mean(scores: dict) -> float:
    """Geometric mean of the scores; 0 when any score is 0 or there are none."""
    values = [v["score"] for v in scores.values()]
    if not values or any(v <= 0 for v in values):
        return 0.0
    return math.prod(values) ** (1.0 / len(values))


class Store:
    """The sqlite database in `<root>/.dejadrew/`. Use as a context manager."""

    def __init__(self, root: Path):
        folder = root / STATE_DIR
        folder.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(folder / "cache.sqlite")
        self.db.row_factory = sqlite3.Row
        self.db.executescript(_SCHEMA)
        self.folder = folder
        if "draw" not in {r["name"] for r in self.db.execute("PRAGMA table_info(scores)")}:
            with contextlib.suppress(sqlite3.OperationalError):  # another process added it just now
                self.db.execute("ALTER TABLE scores ADD COLUMN draw INTEGER")

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *exc) -> None:
        if exc[0] is None:
            self.db.commit()
        self.db.close()

    @contextlib.contextmanager
    def drawing(self, key: str):
        """Hold the draw of `key`: a second call for the same image waits here, in any process.

        The operating system drops the lock when its process ends, so a crash never leaves
        one behind. Keys share 256 lock files; a clash only makes one draw wait for another.
        """
        folder = self.folder / "locks"
        folder.mkdir(exist_ok=True)
        with open(folder / key[:2], "a+b") as file:
            while True:
                try:
                    _try_lock(file)
                    break
                except OSError:
                    time.sleep(0.2)
            try:
                yield
            finally:
                _unlock(file)

    # images
    def image(self, key: str) -> bytes | None:
        """Cached raw model bytes for `key`, or None."""
        row = self.db.execute("SELECT data FROM images WHERE key = ?", (key,)).fetchone()
        return row["data"] if row else None

    def put_image(self, key: str, data: bytes) -> None:
        """Cache raw model bytes under `key`."""
        self.db.execute("INSERT OR REPLACE INTO images VALUES (?, ?)", (key, data))
        self.db.commit()

    # cut-outs
    def cutout(self, key: str) -> bytes | None:
        """The stored cut-out for `key`, or None."""
        row = self.db.execute("SELECT data FROM cutouts WHERE key = ?", (key,)).fetchone()
        return row["data"] if row else None

    def put_cutout(self, key: str, data: bytes, cost: float | None) -> None:
        """Store a cut-out and what it cost."""
        self.db.execute("INSERT OR REPLACE INTO cutouts VALUES (?, ?, ?, ?)", (key, data, cost, time.time()))
        self.db.commit()

    # draws
    def log_draw(self, target, kind, seed, key, input_hash, prompt, instruction, cost, cached, status,
                 message=None) -> int:
        """Append one row to `draws` and return its id."""
        cursor = self.db.execute(
            "INSERT INTO draws (target, kind, seed, key, input_hash, prompt, instruction, time, cost, cached,"
            " status, message) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (target, kind, seed, key, input_hash, prompt, instruction, time.time(), cost, int(cached), status, message),
        )
        self.db.commit()
        return cursor.lastrowid

    def last_draw(self, target: str) -> sqlite3.Row | None:
        """The latest draw of `target`, whatever its status."""
        return self.db.execute("SELECT * FROM draws WHERE target = ? ORDER BY id DESC LIMIT 1", (target,)).fetchone()

    def drawn(self, target: str, seed: int, input_hash: str | None = None) -> sqlite3.Row | None:
        """The latest successful draw or edit of `target` at `seed` (from `input_hash`, when given)."""
        return self.db.execute(
            "SELECT * FROM draws WHERE target = ? AND seed = ? AND input_hash = COALESCE(?, input_hash)"
            " AND status = 'ok' ORDER BY id DESC LIMIT 1",
            (target, seed, input_hash),
        ).fetchone()

    def draw(self, target: str, draw_id: int) -> sqlite3.Row | None:
        """One successful draw of `target`, by its id."""
        return self.db.execute(
            "SELECT * FROM draws WHERE target = ? AND id = ? AND status = 'ok'", (target, draw_id)).fetchone()

    def draws(self, target: str) -> list[sqlite3.Row]:
        """Every draw of `target`, oldest first."""
        return self.db.execute("SELECT * FROM draws WHERE target = ? ORDER BY id", (target,)).fetchall()

    def spend(self) -> dict:
        """Total cost (draws and background removals) and the counts of the whole store."""
        row = self.db.execute(
            "SELECT COUNT(*) AS draws, COALESCE(SUM(cached = 0), 0) AS billed,"
            " COALESCE(SUM(cost), 0) AS cost FROM draws"
        ).fetchone()
        unknown = self.db.execute("SELECT COUNT(*) FROM draws WHERE cached = 0 AND cost IS NULL").fetchone()[0]
        cut = self.db.execute("SELECT COUNT(*) AS n, COALESCE(SUM(cost), 0) AS cost, COALESCE(SUM(cost IS NULL), 0) AS"
                              " unknown FROM cutouts").fetchone()
        return {"cost": round(row["cost"] + cut["cost"], 6), "draws": row["draws"], "billed_draws": row["billed"],
                "bg_removals": cut["n"], "billed_without_cost": unknown + cut["unknown"]}

    # scores
    def put_scores(self, target: str, seed: int, input_hash: str, scores: dict, accepted: bool,
                   draw: int) -> None:
        """Record the scores of one drawn image, replacing earlier scores of the same image."""
        self.db.execute(
            "DELETE FROM scores WHERE target = ? AND seed = ? AND input_hash = ?", (target, seed, input_hash)
        )
        self.db.execute(
            "INSERT INTO scores (target, seed, input_hash, scores, accepted, time, draw) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (target, seed, input_hash, json.dumps(scores), int(accepted), time.time(), draw),
        )
        self.db.commit()

    def score(self, target: str, seed: int, input_hash: str) -> sqlite3.Row | None:
        """The latest scores of `target` drawn at `seed` from `input_hash`, or None."""
        return self.db.execute(
            "SELECT * FROM scores WHERE target = ? AND seed = ? AND input_hash = ? ORDER BY id DESC LIMIT 1",
            (target, seed, input_hash),
        ).fetchone()

    def scores(self, target: str) -> list[sqlite3.Row]:
        """Every score row of `target`, oldest first."""
        return self.db.execute("SELECT * FROM scores WHERE target = ? ORDER BY id", (target,)).fetchall()

    def round(self, target: str) -> list[sqlite3.Row]:
        """Scores since the last accepted one (or all): the attempts of the current round.

        When the latest score is accepted, the round is that accepted attempt
        and the ones before it.
        """
        rows = self.scores(target)
        last = max((i for i, r in enumerate(rows) if r["accepted"]), default=None)
        if last is not None and last == len(rows) - 1:
            before = max((i for i, r in enumerate(rows[:-1]) if r["accepted"]), default=-1)
            return rows[before + 1:]
        return rows[(last + 1) if last is not None else 0:]

    def open_round(self, target: str) -> int:
        """Attempts scored since the last accepted one: 0 right after an accept."""
        rows = self.scores(target)
        last = max((i for i, r in enumerate(rows) if r["accepted"]), default=-1)
        return len(rows) - last - 1
