from __future__ import annotations

from llama_prefix_cache.store import StorePlugin


class DummyStorePlugin(StorePlugin):
    def save(self, filename: str) -> str:
        return filename

    def restore(self, id: str) -> str | None:
        return id
