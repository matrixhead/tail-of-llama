from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from aiohttp import web

from ..db import Db
from ..store import SaveRequest, Store
from .response_processors import (
    ReportSlot,
    ResponseProcessor,
    ResponseReporter,
    StripVerbose,
)

if TYPE_CHECKING:
    from ..backend.llama import LlamaBackend


class Interceptor: ...


@dataclass
class InterceptedRequest:
    body: bytes | None = None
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
        if not request.can_read_body:
            return InterceptedRequest()
        body = json.loads(await request.read())
        strip_verbose = body.get("verbose") is not True
        body["verbose"] = True
        reporter = ReportSlot()
        processors: tuple[ResponseProcessor, ...] = (
            (reporter, StripVerbose()) if strip_verbose else (reporter,)
        )
        prompt = await self.backend.apply_template(body)
        tokens = await self.backend.tokenize(prompt)
        await self.store.restore(0, tokens)
        return InterceptedRequest(json.dumps(body).encode(), processors)

    async def handle_chat_completions_response(
        self,
        request: web.Request,
        intercepted: InterceptedRequest,
        response: web.StreamResponse,
        reporters: dict[type[ResponseReporter[Any]], ResponseReporter[Any]],
    ) -> None:
        slot = reporters[ReportSlot].result
        if slot is None or intercepted.body is None:
            return
        prompt = await self.backend.apply_template(json.loads(intercepted.body))
        tokens = await self.backend.tokenize(prompt)
        await self.store.save_requests.put(SaveRequest(slot, tokens))
