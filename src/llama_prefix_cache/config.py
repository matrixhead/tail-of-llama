from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Config:
    upstream: str
    host: str
    port: int
    store_plugin: str
    client_plugins: list[str]
    path: Path
    db: Path


DEFAULTS: dict[str, Any] = {
    "upstream": "http://127.0.0.1:8081",
    "host": "127.0.0.1",
    "port": 8080,
    "store_plugin": "dummy",
    "client_plugins": [],
    "path": None,
    "db": None,
}


def default_path() -> Path:
    root = os.environ.get("XDG_CONFIG_HOME")
    base = Path(root) if root else Path.home() / ".config"
    return base / "llama-prefix-cache" / "config.toml"


def default_db_path() -> Path:
    root = os.environ.get("XDG_STATE_HOME")
    base = Path(root) if root else Path.home() / ".local" / "state"
    return base / "llama-prefix-cache" / "cache.db"


def read(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    with path.open("rb") as file:
        values = tomllib.load(file)
    unknown = sorted(values.keys() - DEFAULTS.keys())
    if unknown:
        raise ValueError(f"{path}: unknown keys: {', '.join(unknown)}")
    return values


def load(
    file: Path | None,
    *,
    upstream: str | None = None,
    host: str | None = None,
    port: int | None = None,
    store_plugin: str | None = None,
    client_plugins: list[str] | None = None,
    path: Path | None = None,
    db: Path | None = None,
) -> Config:
    values: dict[str, Any] = {**DEFAULTS, **read(file or default_path())}
    overrides = {
        "upstream": upstream,
        "host": host,
        "port": port,
        "store_plugin": store_plugin,
        "client_plugins": client_plugins,
        "path": path,
        "db": db,
    }
    values.update({key: value for key, value in overrides.items() if value is not None})
    if values["path"] is None:
        raise ValueError("path is required")
    return Config(
        upstream=str(values["upstream"]),
        host=str(values["host"]),
        port=int(values["port"]),
        store_plugin=str(values["store_plugin"]),
        client_plugins=list(values["client_plugins"]),
        path=Path(values["path"]).expanduser(),
        db=Path(values["db"]).expanduser() if values["db"] is not None else default_db_path(),
    )
