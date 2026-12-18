from __future__ import annotations

import json
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass

import aiohttp
from aiohttp import web

from .backend import Backend, BackendRequest, BackendResponse

UNFORWARDED = frozenset({"content-length", "host", "transfer-encoding"})


def forwardable(headers: Mapping[str, str]) -> dict[str, str]:
    return {key: value for key, value in headers.items() if key.lower() not in UNFORWARDED}


def _remove_verbose(payload: bytes) -> bytes | None:
    try:
        body = json.loads(payload)
    except Exception:
        return None
    if not isinstance(body, dict) or "__verbose" not in body:
        return None
    del body["__verbose"]
    return json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode()


def _strip_event(frame: bytes) -> bytes:
    if not frame.startswith(b"data: ") or not frame.endswith(b"\n\n"):
        return frame
    payload = frame[6:-2]
    if b"\n" in payload:
        return frame
    stripped = _remove_verbose(payload)
    if stripped is None:
        return frame
    return b"data: " + stripped + b"\n\n"


async def _write_json(response: web.StreamResponse, chunks: AsyncIterator[bytes]) -> None:
    raw = bytearray()
    async for chunk in chunks:
        raw += chunk
    payload = bytes(raw)
    stripped = _remove_verbose(payload)
    await response.write(payload if stripped is None else stripped)


async def _write_sse(response: web.StreamResponse, chunks: AsyncIterator[bytes]) -> None:
    buffer = b""
    async for chunk in chunks:
        buffer += chunk
        while b"\n\n" in buffer:
            frame, buffer = buffer.split(b"\n\n", 1)
            await response.write(_strip_event(frame + b"\n\n"))
    if buffer:
        await response.write(buffer)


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
