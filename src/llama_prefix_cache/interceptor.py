from __future__ import annotations

import asyncio

from .message import InterceptorMessage, ProxyMessage


class Interceptor:
    def __init__(
        self,
        source: asyncio.Queue[ProxyMessage],
        sink: asyncio.Queue[InterceptorMessage],
    ) -> None:
        self.source = source
        self.sink = sink

    async def start(self) -> None:
        while True:
            message = await self.source.get()
            prompt: str | None = None
            if message.request.can_read_body:
                try:
                    body = await message.request.json()
                except ValueError as error:
                    message.done.set_exception(error)
                    continue
                prompt = body.get("prompt")
            await self.sink.put(InterceptorMessage(message.done, prompt))
