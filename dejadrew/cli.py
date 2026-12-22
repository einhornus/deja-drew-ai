"""Command line.

    dejadrew serve                  run the MCP server on stdio
    dejadrew measure <image>...     normalization constants for a style
    dejadrew status <project>       item states and spend of a project
    dejadrew key                    store the OpenRouter key for every agent
"""

from __future__ import annotations

import argparse
import getpass
import json
import sys
from pathlib import Path

from . import config, normalize, quality
from . import style as styles


def _serve(_args: argparse.Namespace) -> int:
    """Run the MCP server on stdio until the client disconnects."""
    from .server import serve

    serve()
    return 0


def _measure(args: argparse.Namespace) -> int:
    """Print normalization.json constants measured from one or more images."""
    paths = [Path(p) for p in args.images]
    measured = [normalize.measure(p) for p in paths]
    out = styles.measured(normalize.average(measured) if len(measured) > 1 else measured[0])
    out["is_monochrome"] = all(normalize.guess_monochrome(p) for p in paths)
    print(json.dumps(out, indent=2))
    return 0


def _status(args: argparse.Namespace) -> int:
    """Print the item states and spend of a project as JSON."""
    print(json.dumps(quality.status(args.project), indent=2))
    return 0


def _key(_args: argparse.Namespace) -> int:
    """Ask for the OpenRouter key without showing it (or read it from a pipe) and store it."""
    if sys.stdin.isatty():
        key = getpass.getpass("OpenRouter API key (not shown): ")
    else:
        key = sys.stdin.readline().lstrip("\ufeff")
    print(f"Saved to {config.save_key(key)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Parse `argv` and run one subcommand. Returns the process exit code."""
    parser = argparse.ArgumentParser(prog="dejadrew", description="Consistent image assets, as an MCP server.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("serve", help="run the MCP server on stdio").set_defaults(run=_serve)
    p = sub.add_parser("measure", help="measure reference drawings for normalization.json")
    p.add_argument("images", nargs="+", help="one or more images; several are averaged")
    p.set_defaults(run=_measure)
    p = sub.add_parser("status", help="item states and spend of a project")
    p.add_argument("project")
    p.set_defaults(run=_status)
    sub.add_parser("key", help="store the OpenRouter key for every agent").set_defaults(run=_key)
    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except (RuntimeError, ValueError, OSError) as exc:
        print(f"dejadrew: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
