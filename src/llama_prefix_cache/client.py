from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class Client(Protocol):
    async def process(self, prompt: str) -> str: ...


class GenericClient(Client): ...
