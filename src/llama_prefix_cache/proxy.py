from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod

from aiohttp import web

from .backend.backend import Backend
from .backend.llama import LlamaBackendRequest
from .hibernation_manager import HibernationManager
from .interceptor.interceptor import LlamaInterceptor
from .interceptor.response_processors import ResponseReporter

CHAT_COMPLETIONS_PATHS = frozenset({"/v1/chat/completions", "/chat/completions"})


class Proxy(ABC):
    def __init__(self, host: str, port: int, backend: Backend) -> None:
        self.host = host
        self.port = port
        self.backend = backend
        self.in_flight_requests = 0
        self.awake = asyncio.Event()
        self.awake.set()

    @abstractmethod
    async def serve(self) -> None: ...

    @abstractmethod
    def hibernate(self) -> None: ...


class LlamaProxy(Proxy):
    def __init__(
        self,
        host: str,
        port: int,
        backend: Backend,
        interceptor: LlamaInterceptor,
        hibernation_manager: HibernationManager,
    ) -> None:
        super().__init__(host, port, backend)
        self.interceptor = interceptor
        self.hibernation_manager = hibernation_manager

    async def handle(self, request: web.Request) -> web.StreamResponse:
        self.hibernation_manager.cancel_timer()
        self.in_flight_requests += 1
        try:
            if not self.awake.is_set():
                await self.hibernation_manager.wake()
            await self.awake.wait()
            if request.path in CHAT_COMPLETIONS_PATHS:
                return await self._handle_chat_completions(request)
            result = await self.backend.handle(LlamaBackendRequest(request))
            return result.response
        finally:
            self.in_flight_requests -= 1
            if self.in_flight_requests == 0 and self.awake.is_set():
                self.hibernation_manager.start_timer()

    async def _handle_chat_completions(self, request: web.Request) -> web.StreamResponse:
        intercepted = await self.interceptor.handle_chat_completions(request)
        try:
            result = await self.backend.handle(
                LlamaBackendRequest(
                    request,
                    intercepted.body,
                    intercepted.processors,
                )
            )
            reporters = {
                type(processor): processor
                for processor in intercepted.processors
                if isinstance(processor, ResponseReporter)
            }
        except BaseException:
            await self.interceptor.handle_chat_completions_response(request, intercepted, None, {})
            raise
        await self.interceptor.handle_chat_completions_response(
            request, intercepted, result.response, reporters
        )
        return result.response

    def hibernate(self) -> None:
        self.awake.clear()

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
