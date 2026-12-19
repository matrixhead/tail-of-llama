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
from .proxy import LlamaProxy, Proxy
from .store import Store


class App:
    clients: dict[str, Client]
    backend: Backend
    proxy: Proxy
    interceptor: LlamaInterceptor

    @classmethod
    def build(cls, config: Config) -> App:
        store = Store()
        store.plugin = load(config.store_plugin)(config.path)
        config.db.parent.mkdir(parents=True, exist_ok=True)
        db = Db(config.db)
        app = cls()
        app.clients = {name: load(name)() for name in config.client_plugins}
        backend = LlamaBackend(config.upstream)
        interceptor = LlamaInterceptor(backend, store, db)
        app.backend = backend
        app.interceptor = interceptor
        app.proxy = LlamaProxy(
            config.host,
            config.port,
            backend,
            interceptor,
        )
        return app

    def run(self) -> None:
        with contextlib.suppress(KeyboardInterrupt):
            asyncio.run(self.proxy.serve())
