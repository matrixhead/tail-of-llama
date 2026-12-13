from __future__ import annotations

import asyncio

from .backend.backend import Backend
from .message import ProxyMessage


class Interceptor:
    def __init__(
        self,
        source: asyncio.Queue[ProxyMessage],
        backend: Backend,
    ) -> None:
        self.source = source
        self.backend = backend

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
