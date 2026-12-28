from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable


class Timer:
    seconds: float
    on_expire: Callable[[], None]
    handle: asyncio.TimerHandle | None

    def __init__(self, seconds: float, on_expire: Callable[[], None]) -> None:
        self.seconds = seconds
        self.on_expire = on_expire
        self.handle = None

    def start(self) -> None:
        self.cancel()
        self.handle = asyncio.get_running_loop().call_later(self.seconds, self._expire)

    def cancel(self) -> None:
        if self.handle is not None:
            self.handle.cancel()
            self.handle = None

    def _expire(self) -> None:
        self.handle = None
        self.on_expire()


class HibernationManager:
    timer: Timer
    hibernate_callback: Callable[[], Awaitable[None]]
    wake_callback: Callable[[], Awaitable[None]]
    expired: asyncio.Event
    lock: asyncio.Lock

    def __init__(
        self,
        seconds: float,
        hibernate: Callable[[], Awaitable[None]],
        wake: Callable[[], Awaitable[None]],
    ) -> None:
        self.timer = Timer(seconds, self._on_expire)
        self.hibernate_callback = hibernate
        self.wake_callback = wake
        self.expired = asyncio.Event()
        self.lock = asyncio.Lock()

    async def start(self) -> None:
        self.start_timer()
        while True:
            await self.expired.wait()
            async with self.lock:
                if not self.expired.is_set():
                    continue
                self.expired.clear()
                # There must be no await points between hibernation starting and the
                # proxy being marked not awake so that no request can come in between.
                await self.hibernate_callback()

    def _on_expire(self) -> None:
        self.expired.set()

    def start_timer(self) -> None:
        self.timer.start()

    def cancel_timer(self) -> None:
        self.timer.cancel()
        self.expired.clear()

    async def wake(self) -> None:
        async with self.lock:
            await self.wake_callback()
