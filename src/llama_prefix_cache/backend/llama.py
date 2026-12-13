from __future__ import annotations

from dataclasses import dataclass

from .backend import Backend, BackendRequest, BackendResponse


@dataclass
class LlamaBackendRequest(BackendRequest): ...


@dataclass
class LlamaBackendResponse(BackendResponse): ...


class LlamaBackend(Backend[LlamaBackendRequest, LlamaBackendResponse]):
    def __init__(self, upstream: str) -> None:
        self.upstream = upstream.rstrip("/")

    async def handle(self, request: LlamaBackendRequest) -> LlamaBackendResponse:
        return LlamaBackendResponse()

    async def save(self, id: int) -> None: ...

    async def restore(self, id: int) -> None: ...
