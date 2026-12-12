from __future__ import annotations

import asyncio
from dataclasses import dataclass

from aiohttp import web


@dataclass
class ProxyMessage:
    request: web.Request
    done: asyncio.Future[None]


@dataclass
class InterceptorMessage:
    done: asyncio.Future[None]
    prompt: str | None = None
