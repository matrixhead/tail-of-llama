from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse


@dataclass
class LlamaProcessInfo:
    total_slots: int
    build_info: str


class LlamaProcess:
    def __init__(
        self,
        executable: Path,
        backend_args: Sequence[str],
        slot_save_path: Path,
        upstream: str = "http://127.0.0.1:8081",
    ) -> None:
        self.executable = executable
        self.backend_args = list(backend_args)
        self.slot_save_path = slot_save_path
        self.upstream = upstream.rstrip("/")
        self.process: asyncio.subprocess.Process | None = None
        self.info: LlamaProcessInfo

    async def spawn(self) -> asyncio.subprocess.Process:
        if self.process is not None:
            return self.process
        address = urlparse(self.upstream)
        argv = [
            str(self.executable),
            *self.backend_args,
            "--host",
            address.hostname or "127.0.0.1",
            "--port",
            str(address.port or 8081),
            "--slot-save-path",
            str(self.slot_save_path),
        ]
        self.process = await asyncio.create_subprocess_exec(*argv)
        return self.process

    async def stop(self) -> None:
        process = self.process
        if process is None or process.returncode is not None:
            self.process = None
            return
        process.terminate()
        try:
            await asyncio.wait_for(process.wait(), timeout=10)
        except TimeoutError:
            process.kill()
            await process.wait()
        self.process = None

    async def supervise(self) -> None:
        if self.process is None:
            return
        code = await self.process.wait()
        raise RuntimeError(f"llama-server exited with code {code}")
