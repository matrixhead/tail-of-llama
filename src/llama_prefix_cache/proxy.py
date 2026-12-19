from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod

from aiohttp import web

from .backend.backend import Backend
from .backend.llama import LlamaBackendRequest
from .interceptor import LlamaInterceptor, ResponseReporter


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
        backend: Backend,
        interceptor: LlamaInterceptor,
    ) -> None:
        super().__init__(host, port, backend)
        self.interceptor = interceptor

    async def handle(self, request: web.Request) -> web.StreamResponse:
        intercepted = await self.interceptor.handle_chat_completions(request)
        result = await self.backend.handle(
            LlamaBackendRequest(
                request,
                intercepted.body,
                intercepted.processors,
            )
        )
        reporters = tuple(
            processor
            for processor in intercepted.processors
            if isinstance(processor, ResponseReporter)
        )
        await self.interceptor.handle_chat_completions_response(request, result.response, reporters)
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
