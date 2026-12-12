from __future__ import annotations

import asyncio

from aiohttp import web

from .message import ProxyMessage


class Proxy:
    def __init__(
        self,
        upstream: str,
        host: str,
        port: int,
        sink: asyncio.Queue[ProxyMessage],
    ) -> None:
        self.upstream = upstream.rstrip("/")
        self.host = host
        self.port = port
        self.sink = sink

    async def handle(self, request: web.Request) -> web.StreamResponse:
        message = ProxyMessage(request, asyncio.get_running_loop().create_future())
        await self.sink.put(message)
        await message.done
        return web.Response()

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
