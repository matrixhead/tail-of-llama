from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS prefixes (
    prefix TEXT PRIMARY KEY,
    id TEXT NOT NULL
)
"""


class Db:
    def __init__(self, path: Path) -> None:
        self.connection = sqlite3.connect(path)
        self.connection.execute(SCHEMA)

    def find(self, text: str) -> str | None:
        row = self.connection.execute(
            "SELECT id FROM prefixes "
            "WHERE prefix <= ? AND substr(?, 1, length(prefix)) = prefix "
            "ORDER BY prefix DESC LIMIT 1",
            (text, text),
        ).fetchone()
        return row[0] if row else None

    def put(self, prefix: str, id: str) -> None:
        self.connection.execute(
            "INSERT INTO prefixes (prefix, id) VALUES (?, ?) "
            "ON CONFLICT(prefix) DO UPDATE SET id = excluded.id",
            (prefix, id),
        )
        self.connection.commit()

    def delete(self, prefix: str) -> None:
        self.connection.execute("DELETE FROM prefixes WHERE prefix = ?", (prefix,))
        self.connection.commit()
