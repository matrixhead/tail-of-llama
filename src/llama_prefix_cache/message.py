from __future__ import annotations

import asyncio
from dataclasses import dataclass

from aiohttp import web


@dataclass
class ProxyMessage:
    request: web.Request
    result: asyncio.Future[web.Request]


@dataclass
class InterceptorMessage:
    done: asyncio.Future[None]
    prompt: str | None = None
