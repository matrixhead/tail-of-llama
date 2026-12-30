from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import TypeAlias

from result import Err, Ok, Result

from .backend.llama import LlamaBackend
from .backend.llama.api import BackendError
from .db import Db, DbError, SlotMeta
from .plugin import Plugin, PluginFailed

StoreError: TypeAlias = BackendError | DbError | PluginFailed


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
        return any(newer.tokens[: len(request.tokens)] == request.tokens for newer in self._queue)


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
            try:
                size = sum(
                    path.stat().st_size for path in self.plugin.path.rglob("*") if path.is_file()
                )
            except OSError:
                # TODO: log prune failure
                continue
            while size > limit:
                match self.db.oldest():
                    case Err():
                        # TODO: log prune failure
                        break
                    case Ok(None):
                        break
                    case Ok((prefix, plugin_id)):
                        match self._plugin_delete(plugin_id):
                            case Err():
                                # TODO: log prune failure
                                break
                            case Ok(deleted):
                                match self.db.delete_prefix(prefix):
                                    case Err():
                                        # TODO: log prune failure
                                        break
                                    case Ok():
                                        size -= deleted

    async def _handle_save_request(self, request: SaveRequest) -> Result[None, StoreError]:
        match await self.backend.save(request.slot):
            case Err(err):
                return Err(err)
            case Ok(filename):
                return self._record(request.tokens, filename)

    def _record(self, tokens: list[int], filename: str) -> Result[None, StoreError]:
        match self._plugin_save(filename):
            case Err(err):
                return Err(err)
            case Ok(saved):
                return self._replace_engulfed(tokens, saved)

    def _replace_engulfed(self, tokens: list[int], saved: SaveResult) -> Result[None, StoreError]:
        match self.db.prefixes_of(tokens):
            case Err(err):
                return Err(err)
            case Ok(prefixes):
                for prefix, old_id in prefixes:
                    if old_id != saved.id:
                        match self._plugin_delete(old_id):
                            case Err(err):
                                return Err(err)
                            case Ok():
                                pass
                    match self.db.delete_prefix(prefix):
                        case Err(err):
                            return Err(err)
                        case Ok():
                            pass
        return self.db.put(
            tokens,
            saved.id,
            SlotMeta(
                build_info=self.backend.process.info.build_info,
                plugin=self.plugin.NAME,
                effective_size=saved.effective_size,
            ),
        )

    def _plugin_restore(self, id: str) -> Result[str | None, PluginFailed]:
        try:
            return Ok(self.plugin.restore(id))
        except Exception as exc:
            return Err(PluginFailed(self.plugin.NAME, exc))

    def _plugin_save(self, filename: str) -> Result[SaveResult, PluginFailed]:
        try:
            return Ok(self.plugin.save(filename))
        except Exception as exc:
            return Err(PluginFailed(self.plugin.NAME, exc))

    def _plugin_delete(self, id: str) -> Result[int, PluginFailed]:
        try:
            return Ok(self.plugin.delete(id))
        except Exception as exc:
            return Err(PluginFailed(self.plugin.NAME, exc))

    async def drain_save_requests(self) -> None:
        while True:
            request = await self.save_requests.get()
            try:
                if self.save_requests.is_engulfed(request):
                    continue
                match await self._handle_save_request(request):
                    case Ok():
                        pass
                    case Err():
                        # TODO: log save failure
                        self.backend.slots.update(request.slot, [])
            finally:
                self.save_requests.task_done()
                self.backend.slots.release(request.slot)

    async def restore(self, slot: int, tokens: list[int]) -> Result[bool, StoreError]:
        found = self.db.find(tokens)
        if found is None:
            return Ok(False)
        plugin_id, _meta = found
        match self._plugin_restore(plugin_id):
            case Err(err):
                return Err(err)
            case Ok(filename):
                if filename is None:
                    return Ok(False)
                match await self.backend.restore(slot, filename):
                    case Err(err):
                        return Err(err)
                    case Ok():
                        return Ok(True)
