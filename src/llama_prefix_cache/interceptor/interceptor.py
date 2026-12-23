from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from aiohttp import web

from ..db import Db
from ..store import SaveRequest, Store
from .response_processors import ResponseProcessor, ResponseReporter

if TYPE_CHECKING:
    from ..backend.llama import LlamaBackend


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
    ) -> None:
        self.backend = backend
        self.store = store
        self.db = db

    async def handle_chat_completions(self, request: web.Request) -> InterceptedRequest:
        body = json.loads(await request.read())
        prompt = await self.backend.apply_template(body)
        tokens = await self.backend.tokenize(prompt)
        selection = await self.backend.slots.select(tokens)
        body["id_slot"] = selection.slot
        if not selection.warm:
            await self.store.restore(selection.slot, tokens)
        return InterceptedRequest(
            json.dumps(body).encode(),
            selection.slot,
            tokens,
        )

    async def handle_chat_completions_response(
        self,
        request: web.Request,
        intercepted: InterceptedRequest,
        response: web.StreamResponse,
        reporters: dict[type[ResponseReporter[Any]], ResponseReporter[Any]],
    ) -> None:
        await self.store.save_requests.put(SaveRequest(intercepted.slot, intercepted.tokens))
        self.backend.slots.update(intercepted.slot, intercepted.tokens)
        self.backend.slots.release(intercepted.slot)
