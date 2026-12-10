from __future__ import annotations

import os
from pathlib import Path

ENV = "LLAMA_PREFIX_CACHE_PLUGINS"


def plugin_dir() -> Path:
    if override := os.environ.get(ENV):
        return Path(override).expanduser()
    if (data := os.environ.get("XDG_DATA_HOME")) and Path(data).is_absolute():
        return Path(data) / "llama-prefix-cache" / "plugins"
    return Path.home() / ".local" / "share" / "llama-prefix-cache" / "plugins"
