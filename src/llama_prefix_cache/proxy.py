from __future__ import annotations

import asyncio

from aiohttp import ClientSession, web


class Proxy:
    def __init__(self, upstream: str, host: str, port: int) -> None:
        self.upstream = upstream.rstrip("/")
        self.host = host
        self.port = port

    async def handle(self, request: web.Request) -> web.StreamResponse:
        skip = {"connection", "content-length", "host", "transfer-encoding"}
        async with (
            ClientSession(auto_decompress=False) as session,
            session.request(
                request.method,
                f"{self.upstream}{request.path_qs}",
                headers={k: v for k, v in request.headers.items() if k.lower() not in skip},
                data=await request.read(),
            ) as upstream,
        ):
            response = web.StreamResponse(
                status=upstream.status,
                headers={k: v for k, v in upstream.headers.items() if k.lower() not in skip},
            )
            await response.prepare(request)
            async for chunk in upstream.content.iter_any():
                await response.write(chunk)
            return response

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
