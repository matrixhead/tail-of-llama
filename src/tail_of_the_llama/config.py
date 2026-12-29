from __future__ import annotations

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class BackendConfig:
    path: Path
    args: list[str]


@dataclass(frozen=True)
class Config:
    host: str
    port: int
    store_plugin: str | None
    client_plugins: list[str]
    path: Path
    db: Path
    backend: BackendConfig
    hibernate_minutes: float
    prune_interval_seconds: float
    max_store_size_gb: float


DEFAULTS: dict[str, Any] = {
    "host": "127.0.0.1",
    "port": 7071,
    "store_plugin": None,
    "client_plugins": [],
    "path": None,
    "db": None,
    "backend": {"path": None, "args": {}},
    "hibernate_minutes": 60.0,
    "prune_interval_seconds": 300.0,
    "max_store_size_gb": 7.0,
}


def default_path() -> Path:
    return Path.cwd() / "config.toml"


def default_db_path() -> Path:
    return Path.cwd() / "cache.db"


def default_store_path() -> Path:
    return Path.cwd() / "store"


def _is_backend_arg_value(value: object) -> bool:
    if isinstance(value, (str, int, float, bool)):
        return True
    return isinstance(value, list) and all(
        isinstance(item, (str, int, float, bool)) for item in value
    )


def _format_backend_arg_value(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _expand_backend_args(args: Mapping[str, Any]) -> list[str]:
    expanded: list[str] = []
    for key, value in args.items():
        flag = key
        if value is True:
            expanded.append(flag)
        elif value is False:
            continue
        elif isinstance(value, list):
            for item in value:
                expanded.extend([flag, _format_backend_arg_value(item)])
        else:
            expanded.extend([flag, _format_backend_arg_value(value)])
    return expanded


def read(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    with path.open("rb") as file:
        values = tomllib.load(file)
    unknown = sorted(values.keys() - DEFAULTS.keys())
    if unknown:
        raise ValueError(f"{path}: unknown keys: {', '.join(unknown)}")
    backend = values.get("backend")
    if backend is not None:
        if not isinstance(backend, dict):
            raise ValueError(f"{path}: backend must be a table")
        unknown = sorted(backend.keys() - {"path", "args"})
        if unknown:
            raise ValueError(f"{path}: unknown backend keys: {', '.join(unknown)}")
        args = backend.get("args", {})
        if not isinstance(args, dict):
            raise ValueError(f"{path}: backend.args must be a table")
        for key, value in args.items():
            if len(key) < 2 or not key.startswith("-") or key.startswith("---") or "=" in key:
                raise ValueError(
                    f'{path}: backend.args keys must be flags such as "-m" or "--cache-reuse"'
                )
            if not _is_backend_arg_value(value):
                raise ValueError(
                    f"{path}: backend.args values must be strings, numbers, booleans, or lists of them"
                )
    return values


def load(
    file: Path | None,
    *,
    host: str | None = None,
    port: int | None = None,
    store_plugin: str | None = None,
    client_plugins: list[str] | None = None,
    path: Path | None = None,
    db: Path | None = None,
    backend: Path | None = None,
    backend_args: list[str] | None = None,
    hibernate_minutes: float | None = None,
    prune_interval_seconds: float | None = None,
    max_store_size_gb: float | None = None,
) -> Config:
    values: dict[str, Any] = {**DEFAULTS, **read(file or default_path())}
    overrides = {
        "host": host,
        "port": port,
        "store_plugin": store_plugin,
        "client_plugins": client_plugins,
        "path": path,
        "db": db,
        "hibernate_minutes": hibernate_minutes,
        "prune_interval_seconds": prune_interval_seconds,
        "max_store_size_gb": max_store_size_gb,
    }
    values.update({key: value for key, value in overrides.items() if value is not None})
    if values["path"] is None:
        values["path"] = default_store_path()
    backend_values = dict(values["backend"])
    if backend is not None:
        backend_values["path"] = backend
    if backend_values.get("path") is None:
        raise ValueError("backend.path is required")
    args = _expand_backend_args(backend_values.get("args", {}))
    if backend_args is not None:
        args += list(backend_args)
    return Config(
        host=str(values["host"]),
        port=int(values["port"]),
        store_plugin=str(values["store_plugin"]) if values["store_plugin"] is not None else None,
        client_plugins=list(values["client_plugins"]),
        path=Path(values["path"]).expanduser(),
        db=Path(values["db"]).expanduser() if values["db"] is not None else default_db_path(),
        backend=BackendConfig(
            path=Path(backend_values["path"]).expanduser(),
            args=args,
        ),
        hibernate_minutes=float(values["hibernate_minutes"]),
        prune_interval_seconds=float(values["prune_interval_seconds"]),
        max_store_size_gb=float(values["max_store_size_gb"]),
    )
