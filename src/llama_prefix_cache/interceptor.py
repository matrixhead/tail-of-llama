from __future__ import annotations

import asyncio


class Interceptor:
    async def start(self) -> None:
        await asyncio.Event().wait()
