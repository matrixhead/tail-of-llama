from __future__ import annotations

import asyncio
from dataclasses import dataclass

from aiohttp import web


class ProxyMessage: ...


@dataclass
class ProxyRequestResult:
    body: bytes | None = None


@dataclass
class ProxyRequestMessage(ProxyMessage):
    request: web.Request
    result: asyncio.Future[ProxyRequestResult]


@dataclass
class ProxyResponseMessage(ProxyMessage):
    request: web.Request
    response: web.StreamResponse
    done: asyncio.Future[None]
