from __future__ import annotations

import asyncio
import contextlib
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
    inbox: asyncio.Queue[object]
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
        inbox: asyncio.Queue[object] = asyncio.Queue()
        app = cls()
        app.inbox = inbox
        app.stores = stores
        app.clients = {name: load(name)() for name in config.clients}
        app.engine = LlamaEngine(inbox)
        app.proxy = Proxy(config.upstream, config.host, config.port)
        return app

    def run(self) -> None:
        with contextlib.suppress(KeyboardInterrupt):
            asyncio.run(self._run())

    async def _run(self) -> None:
        tasks = {
            asyncio.create_task(self.proxy.serve()),
            asyncio.create_task(self.engine.start()),
        }
        try:
            while tasks:
                done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    tasks.discard(task)
                    task.result()
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
