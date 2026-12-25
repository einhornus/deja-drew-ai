"""DejaDrewAI: an MCP server that draws consistent image assets in one style.

Run it with `python -m dejadrew serve`. The agent writes the prompts and
judges the images; the server keeps the project, builds each request,
calls the image model through OpenRouter, normalizes and caches.
"""

__version__ = "0.3.4"
