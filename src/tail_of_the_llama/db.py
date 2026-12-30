from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TypeAlias

from result import Err, Ok, Result

SCHEMA = """
CREATE TABLE IF NOT EXISTS prefixes (
    prefix BLOB PRIMARY KEY,
    id TEXT NOT NULL,
    meta TEXT NOT NULL CHECK (json_valid(meta)),
    last_used INTEGER NOT NULL
)
"""


def _pack_tokens(tokens: Sequence[int]) -> bytes:
    return b"".join(token.to_bytes(4, "big") for token in tokens)


def _is_str(value: object) -> bool:
    return isinstance(value, str)


def _is_size(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


@dataclass(frozen=True)
class Sqlite:
    exc: sqlite3.Error


DbError: TypeAlias = Sqlite


@dataclass(frozen=True)
class SlotMeta:
    build_info: str
    plugin: str
    effective_size: int

    def to_json(self) -> str:
        return json.dumps(asdict(self), sort_keys=True, separators=(",", ":"))

    @classmethod
    def from_json(cls, text: str) -> SlotMeta:
        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError("slot metadata must be a JSON object")
        checks: dict[str, Callable[[object], bool]] = {
            "build_info": _is_str,
            "plugin": _is_str,
            "effective_size": _is_size,
        }
        unknown = sorted(data.keys() - checks.keys())
        if unknown:
            raise ValueError(f"unknown slot metadata fields: {', '.join(unknown)}")
        missing = sorted(checks.keys() - data.keys())
        if missing:
            raise ValueError(f"missing slot metadata fields: {', '.join(missing)}")
        for key, value in data.items():
            if not checks[key](value):
                raise ValueError(f"invalid slot metadata field: {key}")
        return cls(**data)


class Db:
    def __init__(self, path: Path) -> None:
        self.connection = sqlite3.connect(path)
        self.connection.execute(SCHEMA)

    def find(self, tokens: Sequence[int]) -> tuple[str, SlotMeta] | None:
        packed = _pack_tokens(tokens)
        row = self.connection.execute(
            "SELECT prefix, id, meta FROM prefixes "
            "WHERE prefix <= ? AND substr(?, 1, length(prefix)) = prefix "
            "ORDER BY prefix DESC LIMIT 1",
            (packed, packed),
        ).fetchone()
        if not row:
            return None
        self.connection.execute(
            "UPDATE prefixes SET last_used = ? WHERE prefix = ?",
            (time.time_ns(), row[0]),
        )
        self.connection.commit()
        return (row[1], SlotMeta.from_json(row[2]))

    def put(self, tokens: Sequence[int], id: str, meta: SlotMeta) -> Result[None, DbError]:
        try:
            self.connection.execute(
                "INSERT INTO prefixes (prefix, id, meta, last_used) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(prefix) DO UPDATE SET id = excluded.id, meta = excluded.meta, "
                "last_used = excluded.last_used",
                (_pack_tokens(tokens), id, meta.to_json(), time.time_ns()),
            )
            self.connection.commit()
        except sqlite3.Error as exc:
            return Err(Sqlite(exc))
        return Ok(None)

    def oldest(self) -> Result[tuple[bytes, str] | None, DbError]:
        try:
            row = self.connection.execute(
                "SELECT prefix, id FROM prefixes ORDER BY last_used ASC LIMIT 1"
            ).fetchone()
        except sqlite3.Error as exc:
            return Err(Sqlite(exc))
        return Ok((row[0], row[1]) if row else None)

    def prefixes_of(self, tokens: Sequence[int]) -> Result[list[tuple[bytes, str]], DbError]:
        packed = _pack_tokens(tokens)
        try:
            rows = self.connection.execute(
                "SELECT prefix, id FROM prefixes "
                "WHERE prefix <= ? AND substr(?, 1, length(prefix)) = prefix",
                (packed, packed),
            ).fetchall()
        except sqlite3.Error as exc:
            return Err(Sqlite(exc))
        return Ok([(row[0], row[1]) for row in rows])

    def delete_prefix(self, prefix: bytes) -> Result[None, DbError]:
        try:
            self.connection.execute("DELETE FROM prefixes WHERE prefix = ?", (prefix,))
            self.connection.commit()
        except sqlite3.Error as exc:
            return Err(Sqlite(exc))
        return Ok(None)
