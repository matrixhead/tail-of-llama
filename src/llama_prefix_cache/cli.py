from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .app import App
from .config import load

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
        command.add_argument("--config", type=Path, help="config file")
        if name == "serve":
            command.add_argument("--host", help="listen address (default: 127.0.0.1)")
            command.add_argument("--port", type=int, help="listen port (default: 8080)")
            command.add_argument("--backend", type=Path, help="llama-server binary path")
            command.add_argument(
                "--backend-arg",
                action="append",
                dest="backend_args",
                help="raw llama-server argument appended after backend.args",
            )
            command.add_argument("--store-plugin", help="store plugin name")
            command.add_argument(
                "--client-plugin", action="append", dest="client_plugins", help="client plugin name"
            )
            command.add_argument("--path", type=Path, help="store directory")
            command.add_argument("--db", type=Path, help="slot index database path")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0
    if args.command == "serve":
        config = load(
            args.config,
            host=args.host,
            port=args.port,
            store_plugin=args.store_plugin,
            client_plugins=args.client_plugins,
            path=args.path,
            db=args.db,
            backend=args.backend,
            backend_args=args.backend_args,
        )
        App.build(config).run()
        return 0
    print(f"{args.command}: not implemented yet", file=sys.stderr)
    return 1
