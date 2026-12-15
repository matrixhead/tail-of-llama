from __future__ import annotations

import asyncio

from .backend.backend import Backend
from .db import Db
from .message import ProxyMessage
from .store import Store


class Interceptor:
    def __init__(
        self,
        source: asyncio.Queue[ProxyMessage],
        backend: Backend,
        store: Store,
        db: Db,
    ) -> None:
        self.source = source
        self.backend = backend
        self.store = store
        self.db = db

    async def start(self) -> None:
        while True:
            message = await self.source.get()
            if message.request.can_read_body:
                try:
                    await message.request.json()
                except ValueError as error:
                    message.result.set_exception(error)
                    continue
            message.result.set_result(message.request)
