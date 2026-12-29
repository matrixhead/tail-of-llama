from __future__ import annotations

import asyncio
import contextlib

from .backend.llama import LlamaBackend
from .client import Client
from .config import Config
from .db import Db
from .hibernation_manager import HibernationManager
from .interceptor.interceptor import LlamaInterceptor
from .plugin import load
from .proxy import LlamaProxy, Proxy
from .store import DefaultStorePlugin, Store


class App:
    clients: dict[str, Client]
    backend: LlamaBackend
    proxy: Proxy
    interceptor: LlamaInterceptor
    store: Store
    config: Config
    hibernation_manager: HibernationManager

    @classmethod
    def build(cls, config: Config) -> App:
        backend = LlamaBackend(config.backend.path, config.backend.args, config.path)
        config.path.mkdir(parents=True, exist_ok=True)
        config.db.parent.mkdir(parents=True, exist_ok=True)
        db = Db(config.db)
        store_plugin = (
            DefaultStorePlugin
            if config.store_plugin is None or config.store_plugin == DefaultStorePlugin.NAME
            else load(config.store_plugin)
        )
        store = Store(
            store_plugin(config.path),
            backend,
            db,
            config.prune_interval_seconds,
            config.max_store_size_gb,
        )
        app = cls()
        app.config = config
        app.clients = {name: load(name)() for name in config.client_plugins}
        interceptor = LlamaInterceptor(backend, store, db, app.clients)
        app.backend = backend
        app.interceptor = interceptor
        app.store = store
        app.hibernation_manager = HibernationManager(
            config.hibernate_minutes * 60,
            app.hibernate,
            app.wake,
        )
        app.proxy = LlamaProxy(
            config.host,
            config.port,
            backend,
            interceptor,
            app.hibernation_manager,
        )
        return app

    async def wake(self) -> None:
        if self.proxy.awake.is_set():
            return
        await self.backend.start()
        self.proxy.awake.set()

    async def hibernate(self) -> None:
        self.proxy.hibernate()
        await self.store.hibernate()
        await self.backend.hibernate()

    async def _run(self) -> None:
        try:
            await self.backend.start()
            async with asyncio.TaskGroup() as group:
                group.create_task(self.proxy.serve())
                group.create_task(self.store.run())
                group.create_task(self.backend.supervise())
                group.create_task(self.hibernation_manager.start())
        finally:
            self.hibernation_manager.cancel_timer()
            await self.backend.stop()

    def run(self) -> None:
        with contextlib.suppress(KeyboardInterrupt):
            asyncio.run(self._run())
