from __future__ import annotations

import asyncio

from .backend.llama import LlamaBackend
from .db import Db
from .message import ProxyMessage
from .store import Store


class Interceptor: ...


class LlamaInterceptor(Interceptor):
    def __init__(
        self,
        source: asyncio.Queue[ProxyMessage],
        backend: LlamaBackend,
        store: Store,
        db: Db,
    ) -> None:
        self.source = source
        self.backend = backend
        self.store = store
        self.db = db

    async def start(self) -> None:
        while True:
            await self.handle(await self.source.get())

    async def handle(self, message: ProxyMessage) -> str | None:
        if message.request.path in {"/v1/chat/completions", "/chat/completions"}:
            return await self.handle_chat_completions(message)
        return None

    async def handle_chat_completions(self, message: ProxyMessage) -> str | None:
        prompt = None
        if message.request.can_read_body:
            body = await message.request.json()
            prompt = await self.backend.apply_template(body)
        message.result.set_result(message.request)
        return prompt
