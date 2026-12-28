from __future__ import annotations

from abc import ABC, abstractmethod

from aiohttp import web

from .plugin import Plugin


class Client(Plugin, ABC):
    @abstractmethod
    def is_the_client(self, request: web.Request) -> bool: ...

    @abstractmethod
    async def rewrite_prompt(self, prompt: str) -> str: ...


class GenericClient(Client):
    NAME = "generic"
