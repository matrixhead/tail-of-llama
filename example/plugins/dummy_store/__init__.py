from tail_of_the_llama.store import StorePlugin


class DummyStorePlugin(StorePlugin):
    NAME = "dummy-store"

    def save(self, filename: str) -> str:
        return filename

    def restore(self, id: str) -> str | None:
        return id
