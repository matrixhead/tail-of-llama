from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass
from typing import Any, TypeAlias

import aiohttp
from aiohttp import web
from result import Err, Ok, Result

from ...interceptor.response_processors import (
    ResponseProcessor,
    ResponseReporter,
    ResponseTransformer,
)
from ..backend import BackendRequest, BackendResponse

UNFORWARDED = frozenset({"content-length", "host", "transfer-encoding"})


@dataclass(frozen=True)
class Rejected:
    exc: aiohttp.ClientResponseError


@dataclass(frozen=True)
class Unreachable:
    exc: aiohttp.ClientError


BackendError: TypeAlias = Unreachable | Rejected


def forwardable(headers: Mapping[str, str]) -> dict[str, str]:
    return {key: value for key, value in headers.items() if key.lower() not in UNFORWARDED}


def _process_frame(frame: bytes, processors: tuple[ResponseProcessor, ...]) -> bytes:
    for processor in processors:
        if isinstance(processor, ResponseTransformer):
            frame = processor.transform_frame(frame)
        elif isinstance(processor, ResponseReporter):
            processor.report_frame(frame)
    return frame


def _process_body(body: bytes, processors: tuple[ResponseProcessor, ...]) -> bytes:
    for processor in processors:
        if isinstance(processor, ResponseTransformer):
            body = processor.transform_body(body)
        elif isinstance(processor, ResponseReporter):
            processor.report_body(body)
    return body


async def _write_sse(
    response: web.StreamResponse,
    chunks: AsyncIterator[bytes],
    processors: tuple[ResponseProcessor, ...],
) -> None:
    buffer = b""
    async for chunk in chunks:
        buffer += chunk
        while b"\n\n" in buffer:
            frame, buffer = buffer.split(b"\n\n", 1)
            frame += b"\n\n"
            await response.write(_process_frame(frame, processors))
    if buffer:
        await response.write(buffer)


@dataclass
class LlamaBackendRequest(BackendRequest):
    original_request: web.Request
    body: bytes | None = None
    processors: tuple[ResponseProcessor, ...] = ()


@dataclass
class LlamaBackendResponse(BackendResponse):
    response: web.StreamResponse


class LlamaApi:
    def __init__(self, upstream: str = "http://127.0.0.1:8081") -> None:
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
            media_type = upstream.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            if request.processors and media_type == "text/event-stream":
                await _write_sse(response, upstream.content.iter_any(), request.processors)
            elif request.processors and media_type == "application/json":
                payload = await upstream.content.read()
                payload = _process_body(payload, request.processors)
                await response.write(payload)
            else:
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

    async def tokenize(self, prompt: str) -> list[int]:
        async with (
            aiohttp.ClientSession() as session,
            session.post(
                f"{self.upstream}/tokenize",
                json={"content": prompt, "add_special": True},
            ) as response,
        ):
            response.raise_for_status()
            payload = await response.json()
        return payload["tokens"]

    async def health(self) -> None:
        async with (
            aiohttp.ClientSession() as session,
            session.get(f"{self.upstream}/health") as response,
        ):
            response.raise_for_status()

    async def props(self) -> dict[str, Any]:
        async with (
            aiohttp.ClientSession() as session,
            session.get(f"{self.upstream}/props") as response,
        ):
            response.raise_for_status()
            return await response.json()

    async def save(self, id: int) -> Result[str, BackendError]:
        filename = f"{uuid.uuid4().hex}.bin"
        try:
            async with (
                aiohttp.ClientSession() as session,
                session.post(
                    f"{self.upstream}/slots/{id}",
                    params={"action": "save"},
                    json={"filename": filename},
                ) as response,
            ):
                response.raise_for_status()
        except aiohttp.ClientResponseError as exc:
            return Err(Rejected(exc))
        except aiohttp.ClientError as exc:
            return Err(Unreachable(exc))
        return Ok(filename)

    async def restore(self, id: int, filename: str) -> Result[None, BackendError]:
        try:
            async with (
                aiohttp.ClientSession() as session,
                session.post(
                    f"{self.upstream}/slots/{id}",
                    params={"action": "restore"},
                    json={"filename": filename},
                ) as response,
            ):
                response.raise_for_status()
        except aiohttp.ClientResponseError as exc:
            return Err(Rejected(exc))
        except aiohttp.ClientError as exc:
            return Err(Unreachable(exc))
        return Ok(None)
