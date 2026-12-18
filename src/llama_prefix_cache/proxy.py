from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod

from aiohttp import web

from .backend.backend import Backend
from .backend.llama import LlamaBackendRequest
from .message import ProxyMessage, ProxyRequestMessage, ProxyResponseMessage

INTERCEPTED_PATHS = frozenset({"/v1/chat/completions", "/chat/completions"})


class Proxy(ABC):
    def __init__(self, host: str, port: int, backend: Backend) -> None:
        self.host = host
        self.port = port
        self.backend = backend

    @abstractmethod
    async def serve(self) -> None: ...


class LlamaProxy(Proxy):
    def __init__(
        self,
        host: str,
        port: int,
        sink: asyncio.Queue[ProxyMessage],
        backend: Backend,
    ) -> None:
        super().__init__(host, port, backend)
        self.sink = sink

    async def handle(self, request: web.Request) -> web.StreamResponse:
        if request.path in INTERCEPTED_PATHS:
            message = ProxyRequestMessage(request, asyncio.get_running_loop().create_future())
            await self.sink.put(message)
            body = (await message.result).body
        else:
            body = None
        result = await self.backend.handle(LlamaBackendRequest(request, body))
        if request.path in INTERCEPTED_PATHS:
            response_message = ProxyResponseMessage(
                request, result.response, asyncio.get_running_loop().create_future()
            )
            await self.sink.put(response_message)
            await response_message.done
        return result.response

    async def serve(self) -> None:
        app = web.Application()
        app.router.add_route("*", "/{tail:.*}", self.handle)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, self.host, self.port)
        await site.start()
        try:
            await asyncio.Event().wait()
        finally:
            await runner.cleanup()
