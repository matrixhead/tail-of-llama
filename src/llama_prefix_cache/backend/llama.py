from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import aiohttp
from aiohttp import web

from .backend import Backend, BackendRequest, BackendResponse

UNFORWARDED = frozenset({"content-length", "host", "transfer-encoding"})


def forwardable(headers: Mapping[str, str]) -> dict[str, str]:
    return {key: value for key, value in headers.items() if key.lower() not in UNFORWARDED}


@dataclass
class LlamaBackendRequest(BackendRequest):
    original_request: web.Request
    body: bytes | None = None


@dataclass
class LlamaBackendResponse(BackendResponse):
    response: web.StreamResponse


class LlamaBackend(Backend[LlamaBackendRequest, LlamaBackendResponse]):
    def __init__(self, upstream: str) -> None:
        self.upstream = upstream.rstrip("/")

    async def handle(self, request: LlamaBackendRequest) -> LlamaBackendResponse:
        http = request.original_request
        body = request.body if request.body is not None else await http.read()
        async with (
            aiohttp.ClientSession(auto_decompress=False) as session,
            session.request(
                http.method,
                f"{self.upstream}{http.path_qs}",
                headers=forwardable(http.headers),
                data=body,
            ) as upstream,
        ):
            response = web.StreamResponse(
                status=upstream.status,
                headers=forwardable(upstream.headers),
            )
            await response.prepare(http)
            async for chunk in upstream.content.iter_any():
                await response.write(chunk)
            await response.write_eof()
            return LlamaBackendResponse(response)

    async def apply_template(self, body: Mapping[str, object]) -> str:
        async with (
            aiohttp.ClientSession() as session,
            session.post(
                f"{self.upstream}/apply-template",
                json=body,
            ) as response,
        ):
            response.raise_for_status()
            payload = await response.json()
        return payload["prompt"]

    async def save(self, id: int) -> None:
        async with (
            aiohttp.ClientSession() as session,
            session.post(
                f"{self.upstream}/slots/{id}",
                params={"action": "save", "filename": f"slot-{id}.bin"},
            ) as response,
        ):
            response.raise_for_status()

    async def restore(self, id: int) -> None:
        async with (
            aiohttp.ClientSession() as session,
            session.post(
                f"{self.upstream}/slots/{id}",
                params={"action": "restore", "filename": f"slot-{id}.bin"},
            ) as response,
        ):
            response.raise_for_status()
