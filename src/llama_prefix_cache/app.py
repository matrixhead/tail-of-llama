from __future__ import annotations

import asyncio
import contextlib

from .backend.backend import Backend
from .backend.llama import LlamaBackend
from .client import Client
from .config import Config
from .db import Db
from .interceptor import LlamaInterceptor
from .loader import load
from .message import ProxyMessage
from .proxy import LlamaProxy, Proxy
from .store import Store


class App:
    clients: dict[str, Client]
    backend: Backend
    proxy: Proxy
    interceptor: LlamaInterceptor

    @classmethod
    def build(cls, config: Config) -> App:
        to_interceptor: asyncio.Queue[ProxyMessage] = asyncio.Queue()
        store = Store()
        config.db.parent.mkdir(parents=True, exist_ok=True)
        db = Db(config.db)
        app = cls()
        app.clients = {name: load(name)() for name in config.client_plugins}
        app.backend = LlamaBackend(config.upstream)
        app.proxy = LlamaProxy(
            config.host,
            config.port,
            to_interceptor,
            app.backend,
        )
        app.interceptor = LlamaInterceptor(to_interceptor, app.backend, store, db)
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
