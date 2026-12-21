from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import aiohttp
from aiohttp import web

from ..interceptor.response_processors import (
    ResponseProcessor,
    ResponseReporter,
    ResponseTransformer,
)
from .backend import Backend, BackendRequest, BackendResponse

UNFORWARDED = frozenset({"content-length", "host", "transfer-encoding"})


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


class LlamaBackend(Backend[LlamaBackendRequest, LlamaBackendResponse]):
    def __init__(
        self,
        executable: Path,
        backend_args: Sequence[str],
        slot_save_path: Path,
        upstream: str = "http://127.0.0.1:8081",
    ) -> None:
        self.executable = executable
        self.backend_args = list(backend_args)
        self.slot_save_path = slot_save_path
        self.upstream = upstream.rstrip("/")
        self.process: asyncio.subprocess.Process | None = None

    async def start(self) -> None:
        if self.process is not None:
            return
        address = urlparse(self.upstream)
        argv = [
            str(self.executable),
            *self.backend_args,
            "--host",
            address.hostname or "127.0.0.1",
            "--port",
            str(address.port or 8081),
            "--slot-save-path",
            str(self.slot_save_path),
        ]
        self.process = await asyncio.create_subprocess_exec(*argv)
        while True:
            if self.process.returncode is not None:
                raise RuntimeError(f"llama-server exited with code {self.process.returncode}")
            try:
                await self.props()
                return
            except Exception:
                await asyncio.sleep(0.5)

    async def stop(self) -> None:
        process = self.process
        if process is None or process.returncode is not None:
            self.process = None
            return
        process.terminate()
        try:
            await asyncio.wait_for(process.wait(), timeout=10)
        except TimeoutError:
            process.kill()
            await process.wait()
        self.process = None

    async def supervise(self) -> None:
        if self.process is None:
            return
        code = await self.process.wait()
        raise RuntimeError(f"llama-server exited with code {code}")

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

    async def props(self) -> dict[str, Any]:
        async with (
            aiohttp.ClientSession() as session,
            session.get(f"{self.upstream}/props") as response,
        ):
            response.raise_for_status()
            return await response.json()

    async def save(self, id: int) -> str:
        filename = f"{uuid.uuid4().hex}.bin"
        async with (
            aiohttp.ClientSession() as session,
            session.post(
                f"{self.upstream}/slots/{id}",
                params={"action": "save"},
                json={"filename": filename},
            ) as response,
        ):
            response.raise_for_status()
        return filename

    async def restore(self, id: int, filename: str) -> None:
        async with (
            aiohttp.ClientSession() as session,
            session.post(
                f"{self.upstream}/slots/{id}",
                params={"action": "restore"},
                json={"filename": filename},
            ) as response,
        ):
            response.raise_for_status()
