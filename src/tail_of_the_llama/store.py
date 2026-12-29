from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

from .backend.llama import LlamaBackend
from .db import Db, SlotMeta
from .plugin import Plugin

PRUNE_INTERVAL_SECONDS = 300.0


class StorePlugin(Plugin, ABC):
    def __init__(self, path: Path) -> None:
        self.path = path

    @abstractmethod
    def save(self, filename: str) -> str: ...

    @abstractmethod
    def restore(self, id: str) -> str | None: ...


class DefaultStorePlugin(StorePlugin):
    NAME = "default"

    def save(self, filename: str) -> str:
        return filename

    def restore(self, id: str) -> str | None:
        return id


class RungStorePlugin(StorePlugin):
    NAME = "rung"

    def __init__(self, path: Path, rung_enabled: bool = True) -> None:
        super().__init__(path)

    def save(self, filename: str) -> str:
        raise NotImplementedError

    def restore(self, id: str) -> str | None:
        raise NotImplementedError


@dataclass
class SaveRequest:
    slot: int
    tokens: list[int]


class Store:
    def __init__(self, plugin: StorePlugin, backend: LlamaBackend, db: Db) -> None:
        self.plugin = plugin
        self.backend = backend
        self.db = db
        self.save_requests: asyncio.Queue[SaveRequest] = asyncio.Queue()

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
        while True:
            await asyncio.sleep(PRUNE_INTERVAL_SECONDS)
            await self.save_requests.join()
            ...

    async def drain_save_requests(self) -> None:
        while True:
            request = await self.save_requests.get()
            try:
                filename = await self.backend.save(request.slot)
                plugin_id = self.plugin.save(filename)
                self.db.put(
                    request.tokens,
                    plugin_id,
                    SlotMeta(
                        build_info=self.backend.process.info.build_info,
                        plugin=self.plugin.NAME,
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
