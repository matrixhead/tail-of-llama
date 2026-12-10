from __future__ import annotations

from typing import Protocol


class Client(Protocol):
    async def process(self, prompt: str) -> str: ...


class GenericClient(Client): ...
