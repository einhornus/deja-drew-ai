"""The OpenRouter key and the package paths.

The key is looked up in `OPENROUTER_API_KEY` (set in the MCP server config),
then in the nearest `.env` at or above the current folder, then in
`~/.dejadrew/.env`, which `dejadrew key` writes and every agent shares.
"""

from __future__ import annotations

import os
import sys
from importlib import resources
from pathlib import Path

from dotenv import dotenv_values, find_dotenv

APP_TITLE = "DejaDrewAI"
APP_URL = "https://github.com/einhornus/deja-drew-ai"

# Markdown guides served as MCP resources.
RULES_DIR = Path(str(resources.files("dejadrew") / "rules"))

# Ready-made styles, usable by name.
STYLES_DIR = Path(str(resources.files("dejadrew") / "styles"))

KEY_NAME = "OPENROUTER_API_KEY"

# Per-project (and per-style, for samples) database folder.
STATE_DIR = ".dejadrew"


def key_file() -> Path:
    """The user's own key file, shared by every agent on the machine."""
    return Path.home() / STATE_DIR / ".env"


def key_command() -> str:
    """The command that stores the key, for this installation: `dejadrew` itself may not be on the PATH."""
    return f'{"& " if os.name == "nt" else ""}"{sys.executable}" -m dejadrew key'


def _usable(value: str | None) -> str | None:
    """`value` stripped, or None when it is empty or a `${...}` a client left unfilled."""
    value = (value or "").strip()
    return None if not value or value.startswith("${") else value


def api_key() -> str | None:
    """The OpenRouter key, or None. An empty value never hides a key further down the list."""
    if key := _usable(os.environ.get(KEY_NAME)):
        return key
    for file in (find_dotenv(usecwd=True), key_file()):
        if file and Path(file).is_file() and (key := _usable(dotenv_values(file).get(KEY_NAME))):
            return key
    return None


def save_key(key: str) -> Path:
    """Write the key to `key_file()`, readable by the user only, keeping its other lines."""
    key = key.strip()
    if not key or any(c.isspace() or c in "'\"#" for c in key):
        raise ValueError("That is not an OpenRouter key: it must be one word, such as sk-or-v1-...")
    file = key_file()
    file.parent.mkdir(parents=True, exist_ok=True)
    lines = file.read_text(encoding="utf-8").splitlines() if file.is_file() else []
    lines = [line for line in lines if line.split("=", 1)[0].strip() != KEY_NAME] + [f"{KEY_NAME}={key}"]
    tmp = file.with_name(file.name + ".tmp")
    tmp.unlink(missing_ok=True)
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as out:
        out.write("\n".join(lines) + "\n")
    tmp.replace(file)
    return file
