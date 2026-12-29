from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from .backend.llama import LlamaBackend
from .db import Db, SlotMeta
from .plugin import Plugin


@dataclass(frozen=True)
class SaveResult:
    id: str
    effective_size: int


class StorePlugin(Plugin, ABC):
    def __init__(self, path: Path) -> None:
        self.path = path

    @abstractmethod
    def save(self, filename: str) -> SaveResult: ...

    @abstractmethod
    def restore(self, id: str) -> str | None: ...

    @abstractmethod
    def delete(self, id: str) -> int: ...


class DefaultStorePlugin(StorePlugin):
    NAME = "default"

    def save(self, filename: str) -> SaveResult:
        return SaveResult(filename, (self.path / filename).stat().st_size)

    def restore(self, id: str) -> str | None:
        return id

    def delete(self, id: str) -> int:
        path = self.path / id
        try:
            size = path.stat().st_size
        except FileNotFoundError:
            return 0
        path.unlink()
        return size


@dataclass
class SaveRequest:
    slot: int
    tokens: list[int]


class SaveRequestQueue(asyncio.Queue[SaveRequest]):
    _queue: deque[SaveRequest]

    def is_engulfed(self, request: SaveRequest) -> bool:
        return any(
            newer.tokens[: len(request.tokens)] == request.tokens for newer in self._queue
        )


class Store:
    def __init__(
        self,
        plugin: StorePlugin,
        backend: LlamaBackend,
        db: Db,
        prune_interval_seconds: float,
        max_store_size_gb: float,
    ) -> None:
        self.plugin = plugin
        self.backend = backend
        self.db = db
        self.prune_interval_seconds = prune_interval_seconds
        self.max_store_size_gb = max_store_size_gb
        self.save_requests = SaveRequestQueue()

    async def hibernate(self) -> None:
        self.cancel_save_requests()
        await self.save_requests.join()

    def cancel_save_requests(self) -> None:
        while True:
            try:
                request = self.save_requests.get_nowait()
            except asyncio.QueueEmpty:
                break
            self.save_requests.task_done()
            self.backend.slots.release(request.slot)

    async def run(self) -> None:
        async with asyncio.TaskGroup() as group:
            group.create_task(self.drain_save_requests())
            group.create_task(self.prune_lru())

    async def prune_lru(self) -> None:
        limit = self.max_store_size_gb * 1024**3
        while True:
            await asyncio.sleep(self.prune_interval_seconds)
            await self.save_requests.join()
            size = sum(
                path.stat().st_size
                for path in self.plugin.path.rglob("*")
                if path.is_file()
            )
            while size > limit:
                oldest = self.db.oldest()
                if oldest is None:
                    break
                prefix, plugin_id = oldest
                deleted = self.plugin.delete(plugin_id)
                self.db.delete_prefix(prefix)
                size -= deleted

    async def drain_save_requests(self) -> None:
        while True:
            request = await self.save_requests.get()
            try:
                if self.save_requests.is_engulfed(request):
                    continue
                filename = await self.backend.save(request.slot)
                saved = self.plugin.save(filename)
                for prefix, old_id in self.db.prefixes_of(request.tokens):
                    if old_id != saved.id:
                        self.plugin.delete(old_id)
                    self.db.delete_prefix(prefix)
                self.db.put(
                    request.tokens,
                    saved.id,
                    SlotMeta(
                        build_info=self.backend.process.info.build_info,
                        plugin=self.plugin.NAME,
                        effective_size=saved.effective_size,
                    ),
                )
            finally:
                self.save_requests.task_done()
                self.backend.slots.release(request.slot)

    async def restore(self, slot: int, tokens: list[int]) -> bool:
        found = self.db.find(tokens)
        if found is None:
            return False
        plugin_id, _meta = found
        filename = self.plugin.restore(plugin_id)
        if filename is None:
            return False
        await self.backend.restore(slot, filename)
        return True
