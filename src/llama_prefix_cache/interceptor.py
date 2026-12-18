from __future__ import annotations

import asyncio
import json

from .backend.llama import LlamaBackend
from .db import Db
from .message import ProxyMessage, ProxyRequestMessage, ProxyRequestResult, ProxyResponseMessage
from .proxy import INTERCEPTED_PATHS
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
        async with asyncio.TaskGroup() as tg:
            while True:
                tg.create_task(self.handle(await self.source.get()))

    async def handle(self, message: ProxyMessage) -> str | None:
        if isinstance(message, ProxyRequestMessage):
            if message.request.path in INTERCEPTED_PATHS:
                return await self.handle_chat_completions(message)
        elif (
            isinstance(message, ProxyResponseMessage) and message.request.path in INTERCEPTED_PATHS
        ):
            await self.handle_chat_completions_response(message)
        return None

    async def handle_chat_completions(self, message: ProxyRequestMessage) -> str | None:
        if message.request.can_read_body:
            body = json.loads(await message.request.read())
            body["verbose"] = True
            prompt = await self.backend.apply_template(body)
            message.result.set_result(ProxyRequestResult(json.dumps(body).encode()))
            return prompt
        message.result.set_result(ProxyRequestResult())
        return None

    async def handle_chat_completions_response(self, message: ProxyResponseMessage) -> None:
        #TODO: we need take care of the error path
        message.done.set_result(None)
