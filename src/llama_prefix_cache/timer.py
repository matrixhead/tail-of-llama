from __future__ import annotations

import asyncio
from collections.abc import Callable


class Timer:
    seconds: float
    on_expire: Callable[[], None]
    expired: asyncio.Event
    handle: asyncio.TimerHandle | None

    def __init__(self, seconds: float, on_expire: Callable[[], None]) -> None:
        self.seconds = seconds
        self.on_expire = on_expire
        self.expired = asyncio.Event()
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
        self.expired.set()
