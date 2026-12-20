from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from .backend.backend import Backend


class StorePlugin(ABC):
    def __init__(self, path: Path) -> None:
        self.path = path

    @abstractmethod
    def save(self, prefix: Sequence[int], source: Path) -> None: ...

    @abstractmethod
    def restore(self, prefix: Sequence[int], dest: Path) -> int | None: ...


class RungStorePlugin(StorePlugin):
    def __init__(self, path: Path, rung_enabled: bool = True) -> None:
        super().__init__(path)

    def save(self, prefix: Sequence[int], source: Path) -> None:
        raise NotImplementedError

    def restore(self, prefix: Sequence[int], dest: Path) -> int | None:
        raise NotImplementedError


@dataclass
class SaveRequest:
    slot: int


class Store:
    def __init__(self, plugin: StorePlugin, backend: Backend) -> None:
        self.plugin = plugin
        self.backend = backend
        self.save_requests: asyncio.Queue[SaveRequest] = asyncio.Queue()
