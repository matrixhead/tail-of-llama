"""Command-line entry point for llama-prefix-cache."""

from __future__ import annotations

import argparse
import sys

from . import __version__
from .proxy import Proxy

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
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")
    for name, help_text in COMMANDS.items():
        command = subparsers.add_parser(name, help=help_text)
        if name == "serve":
            command.add_argument(
                "--upstream",
                default="http://127.0.0.1:8081",
                help="llama-server address (default: %(default)s)",
            )
            command.add_argument(
                "--host", default="127.0.0.1", help="listen address (default: %(default)s)"
            )
            command.add_argument(
                "--port", type=int, default=8080, help="listen port (default: %(default)s)"
            )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0
    if args.command == "serve":
        Proxy(args.upstream, args.host, args.port).run()
        return 0
    print(f"{args.command}: not implemented yet", file=sys.stderr)
    return 1
