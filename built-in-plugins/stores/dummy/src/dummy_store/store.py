from __future__ import annotations

from tail_of_llama.store import StorePlugin


class DummyStorePlugin(StorePlugin):
    NAME = "dummy"

    def save(self, filename: str) -> str:
        return filename

    def restore(self, id: str) -> str | None:
        return id
