"""Reverse proxy that streams traffic to a stock llama-server."""

from __future__ import annotations

from aiohttp import ClientSession, web


class Proxy:
    """Streams requests to llama-server and responses back to the client."""

    def __init__(self, upstream: str, host: str, port: int) -> None:
        self.upstream = upstream.rstrip("/")
        self.host = host
        self.port = port

    async def handle(self, request: web.Request) -> web.StreamResponse:
        """Forward one request and stream the answer back."""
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

    def run(self) -> None:
        """Serve until interrupted."""
        app = web.Application()
        app.router.add_route("*", "/{tail:.*}", self.handle)
        web.run_app(app, host=self.host, port=self.port)
