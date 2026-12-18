from __future__ import annotations

import json

from aiohttp import web

from .backend.llama import LlamaBackend
from .db import Db
from .store import Store


class Interceptor: ...


class LlamaInterceptor(Interceptor):
    def __init__(
        self,
        backend: LlamaBackend,
        store: Store,
        db: Db,
    ) -> None:
        self.backend = backend
        self.store = store
        self.db = db

    async def handle_chat_completions(self, request: web.Request) -> bytes | None:
        if not request.can_read_body:
            return None
        body = json.loads(await request.read())
        body["verbose"] = True
        await self.backend.apply_template(body)
        return json.dumps(body).encode()

    async def handle_chat_completions_response(
        self, request: web.Request, response: web.StreamResponse
    ) -> None:
        # TODO: we need take care of the error path
        ...
