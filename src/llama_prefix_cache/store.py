from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

from .backend.backend import Backend
from .db import Db
from .plugin import Plugin


class StorePlugin(Plugin, ABC):
    def __init__(self, path: Path) -> None:
        self.path = path

    @abstractmethod
    def save(self, filename: str) -> str: ...

    @abstractmethod
    def restore(self, id: str) -> str | None: ...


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
    def __init__(self, plugin: StorePlugin, backend: Backend, db: Db) -> None:
        self.plugin = plugin
        self.backend = backend
        self.db = db
        self.save_requests: asyncio.Queue[SaveRequest] = asyncio.Queue()

    async def drain_save_requests(self, idle: asyncio.Event) -> None:
        while True:
            await idle.wait()
            request = await self.save_requests.get()
            try:
                await idle.wait()
                await self.backend.save(request.slot)
                self.plugin.save(f"slot-{request.slot}.bin")
            finally:
                self.save_requests.task_done()
