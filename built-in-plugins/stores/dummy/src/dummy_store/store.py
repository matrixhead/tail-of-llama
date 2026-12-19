from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from llama_prefix_cache.store import StorePlugin


class DummyStorePlugin(StorePlugin):
    def save(self, prefix: Sequence[int], source: Path) -> None: ...

    def restore(self, prefix: Sequence[int], dest: Path) -> int | None: ...
