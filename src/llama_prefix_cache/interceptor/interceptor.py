from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from aiohttp import web

from ..backend.llama import LlamaBackend
from ..client import Client
from ..db import Db
from ..store import SaveRequest, Store
from .response_processors import ResponseProcessor, ResponseReporter


class Interceptor: ...


@dataclass
class InterceptedRequest:
    body: bytes
    slot: int
    tokens: list[int]
    processors: tuple[ResponseProcessor, ...] = ()


class LlamaInterceptor(Interceptor):
    def __init__(
        self,
        backend: LlamaBackend,
        store: Store,
        db: Db,
        clients: Mapping[str, Client],
    ) -> None:
        self.backend = backend
        self.store = store
        self.db = db
        self.clients = clients

    async def handle_chat_completions(self, request: web.Request) -> InterceptedRequest:
        body = json.loads(await request.read())
        prompt = await self.backend.apply_template(body)
        for client in self.clients.values():
            if client.is_the_client(request):
                prompt = await client.rewrite_prompt(prompt)
                break
        tokens = await self.backend.tokenize(prompt)
        selection = await self.backend.slots.select(tokens)
        try:
            body["id_slot"] = selection.slot
            if not selection.warm:
                await self.store.restore(selection.slot, tokens)
        except BaseException:
            self.backend.slots.update(selection.slot, [])
            self.backend.slots.release(selection.slot)
            raise
        return InterceptedRequest(
            json.dumps(body).encode(),
            selection.slot,
            tokens,
        )

    async def handle_chat_completions_response(
        self,
        request: web.Request,
        intercepted: InterceptedRequest,
        response: web.StreamResponse | None,
        reporters: dict[type[ResponseReporter[Any]], ResponseReporter[Any]],
    ) -> None:
        if response is None:
            self.backend.slots.update(intercepted.slot, [])
            self.backend.slots.release(intercepted.slot)
            return
        self.backend.slots.update(intercepted.slot, intercepted.tokens)
        self.store.save_requests.put_nowait(SaveRequest(intercepted.slot, intercepted.tokens))
