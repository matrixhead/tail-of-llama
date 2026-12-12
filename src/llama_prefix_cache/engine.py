from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod

from .message import InterceptorMessage


class Engine(ABC):
    def __init__(self, source: asyncio.Queue[InterceptorMessage]) -> None:
        self.source = source

    @abstractmethod
    async def start(self) -> None: ...


class LlamaEngine(Engine):
    async def start(self) -> None:
        while True:
            message = await self.source.get()
            message.done.set_result(None)
