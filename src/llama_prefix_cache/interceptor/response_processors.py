from __future__ import annotations

import json
from abc import ABC, abstractmethod
from typing import Generic, TypeVar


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
