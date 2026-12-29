from tail_of_the_llama.store import SaveResult, StorePlugin


class DummyStorePlugin(StorePlugin):
    NAME = "dummy-store"

    def save(self, filename: str) -> SaveResult:
        return SaveResult(filename, (self.path / filename).stat().st_size)

    def restore(self, id: str) -> str | None:
        return id

    def delete(self, id: str) -> int:
        path = self.path / id
        try:
            size = path.stat().st_size
        except FileNotFoundError:
            return 0
        path.unlink()
        return size
