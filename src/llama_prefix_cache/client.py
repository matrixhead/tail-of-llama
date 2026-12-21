from __future__ import annotations

from typing import Protocol, runtime_checkable

from .plugin import Plugin


@runtime_checkable
class Client(Plugin, Protocol):
    async def process(self, prompt: str) -> str: ...


class GenericClient(Client):
    NAME = "generic"
