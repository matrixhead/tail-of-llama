from __future__ import annotations

import asyncio
import contextlib
from dataclasses import dataclass
from pathlib import Path

from .backend.backend import Backend
from .backend.llama import LlamaBackend
from .client import Client
from .interceptor import Interceptor
from .loader import load
from .message import ProxyMessage
from .proxy import LlamaProxy, Proxy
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
    clients: dict[str, Client]
    backend: Backend
    proxy: Proxy
    interceptor: Interceptor

    @classmethod
    def build(cls, config: Config) -> App:
        to_interceptor: asyncio.Queue[ProxyMessage] = asyncio.Queue()
        store = Store()
        app = cls()
        app.clients = {name: load(name)() for name in config.clients}
        app.backend = LlamaBackend(config.upstream)
        app.proxy = LlamaProxy(
            config.host,
            config.port,
            to_interceptor,
            app.backend,
        )
        app.interceptor = Interceptor(to_interceptor, app.backend, store)
        return app

    def run(self) -> None:
        with contextlib.suppress(KeyboardInterrupt):
            asyncio.run(self._run())

    async def _run(self) -> None:
        async with asyncio.TaskGroup() as tg:
            tg.create_task(self.proxy.serve())
            tg.create_task(self.interceptor.start())
            tg.create_task(self._background())

    async def _background(self) -> None:
        await asyncio.Event().wait()
