from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

import aiohttp

EventHandler = Callable[[Mapping[str, Any]], Awaitable[None]]
ConnectionHandler = Callable[[bool], Awaitable[None]]
logger = logging.getLogger(__name__)


class LlamaEventStream:
    def __init__(self, upstream: str, reconnect_delay: float = 0.5) -> None:
        self.upstream = upstream.rstrip("/")
        self.reconnect_delay = reconnect_delay
        self._event_handlers: list[EventHandler] = []
        self._connection_handlers: list[ConnectionHandler] = []
        self._task: asyncio.Task[None] | None = None

    def subscribe(self, handler: EventHandler) -> None:
        self._event_handlers.append(handler)

    def subscribe_connection(self, handler: ConnectionHandler) -> None:
        self._connection_handlers.append(handler)

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        task = self._task
        self._task = None
        if task is None:
            return
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    async def _run(self) -> None:
        while True:
            connected = False
            try:
                timeout = aiohttp.ClientTimeout(total=None, sock_connect=5, sock_read=None)
                async with (
                    aiohttp.ClientSession(timeout=timeout) as session,
                    session.get(f"{self.upstream}/models/sse") as response,
                ):
                    response.raise_for_status()
                    connected = True
                    await self._connection(True)
                    await self._read(response)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.debug("llama event stream error", exc_info=True)
            if connected:
                await self._connection(False)
            await asyncio.sleep(self.reconnect_delay)

    async def _read(self, response: aiohttp.ClientResponse) -> None:
        data: list[str] = []
        while True:
            raw = await response.content.readline()
            if not raw:
                break
            line = raw.decode("utf-8").rstrip("\r\n")
            if not line:
                await self._flush(data)
                continue
            if line.startswith(":"):
                continue
            field, separator, value = line.partition(":")
            if not separator or field != "data":
                continue
            data.append(value.removeprefix(" "))
        await self._flush(data)

    async def _flush(self, data: list[str]) -> None:
        if not data:
            return
        text = "\n".join(data)
        data.clear()
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            logger.debug("invalid llama event payload")
            return
        if isinstance(payload, Mapping):
            await self._event(payload)

    async def _event(self, event: Mapping[str, Any]) -> None:
        for handler in self._event_handlers:
            try:
                await handler(event)
            except Exception:
                logger.exception("llama event handler failed")

    async def _connection(self, connected: bool) -> None:
        for handler in self._connection_handlers:
            try:
                await handler(connected)
            except Exception:
                logger.exception("llama connection handler failed")
