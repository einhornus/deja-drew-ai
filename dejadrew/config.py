"""The OpenRouter key and the package paths.

The key comes from `OPENROUTER_API_KEY`, set in the MCP server config. When
the environment has none, the nearest `.env` at or above the current folder
is read.
"""

from __future__ import annotations

import os
from importlib import resources
from pathlib import Path

from dotenv import find_dotenv, load_dotenv

APP_TITLE = "DejaDrewAI"
APP_URL = "https://github.com/einhornus/deja-drew-ai"

# Markdown guides served as MCP resources.
RULES_DIR = Path(str(resources.files("dejadrew") / "rules"))

# Per-project (and per-style, for samples) database folder.
STATE_DIR = ".dejadrew"


def api_key() -> str | None:
    """The OpenRouter key from the environment (or the nearest `.env`), or None."""
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        found = find_dotenv(usecwd=True)
        if found:
            load_dotenv(found, override=False)
            key = os.environ.get("OPENROUTER_API_KEY")
    return key.strip() if key and key.strip() else None
