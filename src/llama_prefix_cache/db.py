from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS prefixes (
    prefix BLOB PRIMARY KEY,
    id TEXT NOT NULL,
    meta TEXT NOT NULL CHECK (json_valid(meta))
)
"""


def _pack_tokens(tokens: Sequence[int]) -> bytes:
    return b"".join(token.to_bytes(4, "big") for token in tokens)


def _is_str(value: object) -> bool:
    return isinstance(value, str)


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_bool(value: object) -> bool:
    return isinstance(value, bool)


def _optional(check: Callable[[object], bool]) -> Callable[[object], bool]:
    return lambda value: value is None or check(value)


def _list_of(check: Callable[[object], bool]) -> Callable[[object], bool]:
    return lambda value: isinstance(value, list) and all(check(item) for item in value)


@dataclass(frozen=True)
class SlotMeta:
    sha256: str
    size: int
    n_ctx: int
    model_sha256: str
    kv_cache_type_k: str
    kv_cache_type_v: str
    flash_attn: str
    rope_freq_base: float
    rope_freq_scale: float
    rope_scaling_type: str
    yarn_ext_factor: float
    yarn_attn_factor: float
    yarn_beta_fast: float
    yarn_beta_slow: float
    yarn_orig_ctx: int
    swa_full: bool
    kv_unified: bool
    n_parallel: int
    build_info: str
    state_seq_version: int
    server_tokens_version: int
    chat_template_sha256: str
    plugin: str
    mmproj_sha256: str | None = None
    lora_sha256: list[str] = field(default_factory=list)
    lora_scales: list[float] = field(default_factory=list)
    draft_model_sha256: str | None = None
    slot_ckpt_version: int | None = None
    slot_draft_version: int | None = None
    mtmd_version: int | None = None
    media: list[str] = field(default_factory=list)
    plugin_data: dict[str, object] = field(default_factory=dict)

    def to_json(self) -> str:
        return json.dumps(asdict(self), sort_keys=True, separators=(",", ":"))

    @classmethod
    def from_json(cls, text: str) -> SlotMeta:
        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError("slot metadata must be a JSON object")
        checks: dict[str, Callable[[object], bool]] = {
            "sha256": _is_str,
            "size": _is_int,
            "n_ctx": _is_int,
            "model_sha256": _is_str,
            "kv_cache_type_k": _is_str,
            "kv_cache_type_v": _is_str,
            "flash_attn": _is_str,
            "rope_freq_base": _is_number,
            "rope_freq_scale": _is_number,
            "rope_scaling_type": _is_str,
            "yarn_ext_factor": _is_number,
            "yarn_attn_factor": _is_number,
            "yarn_beta_fast": _is_number,
            "yarn_beta_slow": _is_number,
            "yarn_orig_ctx": _is_int,
            "swa_full": _is_bool,
            "kv_unified": _is_bool,
            "n_parallel": _is_int,
            "build_info": _is_str,
            "state_seq_version": _is_int,
            "server_tokens_version": _is_int,
            "chat_template_sha256": _is_str,
            "plugin": _is_str,
            "mmproj_sha256": _optional(_is_str),
            "lora_sha256": _list_of(_is_str),
            "lora_scales": _list_of(_is_number),
            "draft_model_sha256": _optional(_is_str),
            "slot_ckpt_version": _optional(_is_int),
            "slot_draft_version": _optional(_is_int),
            "mtmd_version": _optional(_is_int),
            "media": _list_of(_is_str),
            "plugin_data": lambda value: isinstance(value, dict),
        }
        unknown = sorted(data.keys() - checks.keys())
        if unknown:
            raise ValueError(f"unknown slot metadata fields: {', '.join(unknown)}")
        optional = {
            "mmproj_sha256",
            "lora_sha256",
            "lora_scales",
            "draft_model_sha256",
            "slot_ckpt_version",
            "slot_draft_version",
            "mtmd_version",
            "media",
            "plugin_data",
        }
        missing = sorted(checks.keys() - optional - data.keys())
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
            "SELECT id, meta FROM prefixes "
            "WHERE prefix <= ? AND substr(?, 1, length(prefix)) = prefix "
            "ORDER BY prefix DESC LIMIT 1",
            (packed, packed),
        ).fetchone()
        return (row[0], SlotMeta.from_json(row[1])) if row else None

    def put(self, tokens: Sequence[int], id: str, meta: SlotMeta) -> None:
        self.connection.execute(
            "INSERT INTO prefixes (prefix, id, meta) VALUES (?, ?, ?) "
            "ON CONFLICT(prefix) DO UPDATE SET id = excluded.id, meta = excluded.meta",
            (_pack_tokens(tokens), id, meta.to_json()),
        )
        self.connection.commit()

    def delete(self, tokens: Sequence[int]) -> None:
        self.connection.execute("DELETE FROM prefixes WHERE prefix = ?", (_pack_tokens(tokens),))
        self.connection.commit()
