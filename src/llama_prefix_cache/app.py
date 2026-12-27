from __future__ import annotations

import asyncio
import contextlib

from .backend.llama import LlamaBackend
from .client import Client
from .config import Config
from .db import Db
from .interceptor.interceptor import LlamaInterceptor
from .plugin import load
from .proxy import LlamaProxy, Proxy
from .store import Store
from .timer import Timer


class App:
    clients: dict[str, Client]
    backend: LlamaBackend
    proxy: Proxy
    interceptor: LlamaInterceptor
    store: Store
    config: Config
    hibernate_timer: Timer

    @classmethod
    def build(cls, config: Config) -> App:
        backend = LlamaBackend(config.backend.path, config.backend.args, config.path)
        config.path.mkdir(parents=True, exist_ok=True)
        config.db.parent.mkdir(parents=True, exist_ok=True)
        db = Db(config.db)
        store = Store(load(config.store_plugin)(config.path), backend, db)
        app = cls()
        app.config = config
        app.clients = {name: load(name)() for name in config.client_plugins}
        interceptor = LlamaInterceptor(backend, store, db, app.clients)
        app.backend = backend
        app.interceptor = interceptor
        app.store = store
        app.hibernate_timer = Timer(
            config.hibernate_minutes * 60,
            app._on_hibernate_timer,
        )
        app.proxy = LlamaProxy(
            config.host,
            config.port,
            backend,
            interceptor,
            app.hibernate_timer,
            app.wake,
        )
        return app

    async def wake(self) -> None:
        await self.backend.start()
        self.proxy.awake.set()

    def _on_hibernate_timer(self) -> None:
        self.proxy.hibernate()

    async def _hibernate_when_expired(self) -> None:
        while True:
            await self.hibernate_timer.expired.wait()
            self.hibernate_timer.expired.clear()
            await self.hibernate()

    async def hibernate(self) -> None:
        self.proxy.hibernate()
        await self.store.hibernate()
        await self.backend.hibernate()

    async def _run(self) -> None:
        try:
            await self.backend.start()
            async with asyncio.TaskGroup() as group:
                self.hibernate_timer.start()
                group.create_task(self.proxy.serve())
                group.create_task(self.store.drain_save_requests())
                group.create_task(self.backend.supervise())
                group.create_task(self._hibernate_when_expired())
        finally:
            self.hibernate_timer.cancel()
            await self.backend.stop()

    def run(self) -> None:
        with contextlib.suppress(KeyboardInterrupt):
            asyncio.run(self._run())
