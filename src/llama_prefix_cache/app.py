from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .client import Client
from .engine import Engine, LlamaEngine
from .loader import load
from .proxy import Proxy
from .store import Store


@dataclass(frozen=True)
class Config:
    upstream: str
    host: str
    port: int
    stores: list[str]
    clients: list[str]
    path: Path | None


class App:
    stores: dict[str, Store]
    clients: dict[str, Client]
    engine: Engine
    proxy: Proxy

    @classmethod
    def build(cls, config: Config) -> App:
        path = config.path
        stores: dict[str, Store] = {}
        if config.stores:
            if path is None:
                raise ValueError("--store requires --path")
            stores = {name: load(name)(path) for name in config.stores}
        app = cls()
        app.stores = stores
        app.clients = {name: load(name)() for name in config.clients}
        app.engine = LlamaEngine()
        app.proxy = Proxy(config.upstream, config.host, config.port)
        return app

    def run(self) -> None:
        raise NotImplementedError
