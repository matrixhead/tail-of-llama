"""Command-line interface for llama-prefix-cache.

The commands are intentionally stubbed for now; the package scaffold exists so
the entry point and install path are stable before implementation lands.
"""

from __future__ import annotations

import argparse
import sys

from . import __version__

COMMANDS = {
    "serve": "run the proxy in front of llama-server",
    "status": "show cache size, nodes, and hits",
    "warm": "prefill and save a known prefix",
    "prune": "evict unused nodes",
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="llama-prefix-cache",
        description="Persistent, restart-safe prefix caching for stock llama.cpp.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")
    for name, help_text in COMMANDS.items():
        subparsers.add_parser(name, help=help_text)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0
    print(f"{args.command}: not implemented yet", file=sys.stderr)
    return 1
