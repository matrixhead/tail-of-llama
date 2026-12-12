from __future__ import annotations

import asyncio
import contextlib
from dataclasses import dataclass
from pathlib import Path

from .client import Client
from .engine import Engine, LlamaEngine
from .interceptor import Interceptor
from .loader import load
from .message import InterceptorMessage, ProxyMessage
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
    interceptor: Interceptor

    @classmethod
    def build(cls, config: Config) -> App:
        path = config.path
        stores: dict[str, Store] = {}
        if config.stores:
            if path is None:
                raise ValueError("--store requires --path")
            stores = {name: load(name)(path) for name in config.stores}
        # --- queues ---
        to_interceptor: asyncio.Queue[ProxyMessage] = asyncio.Queue()
        to_engine: asyncio.Queue[InterceptorMessage] = asyncio.Queue()
        # ---
        app = cls()
        app.stores = stores
        app.clients = {name: load(name)() for name in config.clients}
        app.engine = LlamaEngine(to_engine)
        app.proxy = Proxy(config.upstream, config.host, config.port, to_interceptor)
        app.interceptor = Interceptor(to_interceptor, to_engine)
        return app

    def run(self) -> None:
        with contextlib.suppress(KeyboardInterrupt):
            asyncio.run(self._run())

    async def _run(self) -> None:
        async with asyncio.TaskGroup() as tg:
            tg.create_task(self.proxy.serve())
            tg.create_task(self.engine.start())
            tg.create_task(self.interceptor.start())
            tg.create_task(self._background())

    async def _background(self) -> None:
        await asyncio.Event().wait()
