from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod


class Engine(ABC):
    def __init__(self, inbox: asyncio.Queue[object]) -> None:
        self.inbox = inbox

    @abstractmethod
    async def start(self) -> None: ...


class LlamaEngine(Engine):
    async def start(self) -> None:
        while True:
            await self.inbox.get()
