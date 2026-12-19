from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Generic, TypeVar

from aiohttp import web

from .db import Db
from .store import Store

if TYPE_CHECKING:
    from .backend.llama import LlamaBackend

INTERCEPTED_PATHS = frozenset({"/v1/chat/completions", "/chat/completions"})


class Interceptor: ...


class ResponseProcessor: ...


class ResponseTransformer(ResponseProcessor, ABC):
    @abstractmethod
    def transform_frame(self, frame: bytes) -> bytes: ...
    @abstractmethod
    def transform_body(self, body: bytes) -> bytes: ...


T = TypeVar("T")


class ResponseReporter(ResponseProcessor, ABC, Generic[T]):
    result: T

    @abstractmethod
    def report_frame(self, frame: bytes) -> None: ...
    @abstractmethod
    def report_body(self, body: bytes) -> None: ...


class StripVerbose(ResponseTransformer):
    def _strip(self, payload: bytes) -> bytes | None:
        try:
            body = json.loads(payload)
        except Exception:
            return None
        if not isinstance(body, dict) or "__verbose" not in body:
            return None
        del body["__verbose"]
        return json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode()

    def transform_frame(self, frame: bytes) -> bytes:
        if not frame.startswith(b"data: ") or not frame.endswith(b"\n\n"):
            return frame
        payload = frame[6:-2]
        if b"\n" in payload:
            return frame
        stripped = self._strip(payload)
        if stripped is None:
            return frame
        return b"data: " + stripped + b"\n\n"

    def transform_body(self, body: bytes) -> bytes:
        stripped = self._strip(body)
        return body if stripped is None else stripped


class ReportSlot(ResponseReporter[int | None]):
    def __init__(self) -> None:
        self.result: int | None = None

    def _report(self, payload: bytes) -> None:
        try:
            body = json.loads(payload)
        except Exception:
            return
        if not isinstance(body, dict):
            return
        verbose = body.get("__verbose")
        if not isinstance(verbose, dict):
            return
        slot = verbose.get("id_slot")
        if isinstance(slot, int) and not isinstance(slot, bool):
            self.result = slot

    def report_frame(self, frame: bytes) -> None:
        if not frame.startswith(b"data: ") or not frame.endswith(b"\n\n"):
            return
        payload = frame[6:-2]
        if b"\n" in payload:
            return
        self._report(payload)

    def report_body(self, body: bytes) -> None:
        self._report(body)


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
        if request.path not in INTERCEPTED_PATHS or not request.can_read_body:
            return InterceptedRequest()
        body = json.loads(await request.read())
        strip_verbose = body.get("verbose") is not True
        body["verbose"] = True
        await self.backend.apply_template(body)
        reporter = ReportSlot()
        processors: tuple[ResponseProcessor, ...] = (
            (reporter, StripVerbose()) if strip_verbose else (reporter,)
        )
        return InterceptedRequest(json.dumps(body).encode(), processors)

    async def handle_chat_completions_response(
        self,
        request: web.Request,
        response: web.StreamResponse,
        reporters: tuple[ResponseReporter[Any], ...],
    ) -> None:
        if request.path not in INTERCEPTED_PATHS:
            return
        slot = next(
            (reporter.result for reporter in reporters if isinstance(reporter, ReportSlot)),
            None,
        )
        if slot is None:
            return
        # TODO: we need take care of the error path
        ...
