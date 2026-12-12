from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod

from .message import InterceptorMessage


class Engine(ABC):
    def __init__(self, source: asyncio.Queue[InterceptorMessage]) -> None:
        self.source = source

    @abstractmethod
    async def start(self) -> None: ...

    @abstractmethod
    async def save(self, id: int) -> None: ...

    @abstractmethod
    async def restore(self, id: int) -> None: ...


class LlamaEngine(Engine):
    async def start(self) -> None:
        while True:
            message = await self.source.get()
            message.done.set_result(None)

    async def save(self, id: int) -> None: ...

    async def restore(self, id: int) -> None: ...
