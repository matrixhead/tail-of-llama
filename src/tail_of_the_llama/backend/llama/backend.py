from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from result import Result

from ..backend import Backend
from .api import BackendError, LlamaApi, LlamaBackendRequest, LlamaBackendResponse
from .events import LlamaEventStream
from .process import LlamaProcess, LlamaProcessInfo
from .slots import SlotManager


class LlamaBackend(Backend[LlamaBackendRequest, LlamaBackendResponse]):
    def __init__(
        self,
        executable: Path,
        backend_args: Sequence[str],
        slot_save_path: Path,
        upstream: str = "http://127.0.0.1:8081",
    ) -> None:
        self.api = LlamaApi(upstream)
        self.events = LlamaEventStream(upstream)
        self.process = LlamaProcess(executable, backend_args, slot_save_path, upstream)
        self.slots: SlotManager
        self._hibernating = False
        self._running = asyncio.Event()

    async def start(self) -> None:
        process = await self.process.spawn()
        while True:
            if process.returncode is not None:
                raise RuntimeError(f"llama-server exited with code {process.returncode}")
            try:
                await self.api.health()
                break
            except Exception:
                await asyncio.sleep(0.5)
        props = await self.api.props()
        self.process.info = LlamaProcessInfo(
            total_slots=props["total_slots"],
            build_info=props["build_info"],
        )
        self.slots = SlotManager(total_slots=self.process.info.total_slots)
        self.events.start()
        self._hibernating = False
        self._running.set()

    async def stop(self) -> None:
        await self.events.stop()
        await self.process.stop()

    async def hibernate(self) -> None:
        self._hibernating = True
        self._running.clear()
        await self.events.stop()
        await self.process.stop()
        self.slots.clear()

    async def supervise(self) -> None:
        while True:
            await self._running.wait()
            try:
                await self.process.supervise()
            except RuntimeError:
                if not self._hibernating:
                    raise

    async def handle(self, request: LlamaBackendRequest) -> LlamaBackendResponse:
        return await self.api.handle(request)

    async def apply_template(self, body: Mapping[str, object]) -> str:
        return await self.api.apply_template(body)

    async def tokenize(self, prompt: str) -> list[int]:
        return await self.api.tokenize(prompt)

    async def props(self) -> dict[str, Any]:
        return await self.api.props()

    async def save(self, id: int) -> Result[str, BackendError]:
        return await self.api.save(id)

    async def restore(self, id: int, filename: str) -> Result[None, BackendError]:
        return await self.api.restore(id, filename)
