# llama-prefix-cache

Persistent, restart-safe prefix caching for **stock** [`llama.cpp`](https://github.com/ggml-org/llama.cpp)
servers.

Agentic clients re-send the same large block of tool definitions and system prompt on every
turn. On a laptop GPU that block is the dominant cost of the first token — and it is paid
again after every restart. `llama-prefix-cache` sits in front of `llama-server`, stores the
expensive state on disk, and puts it back before the model starts working.

No patches, no forks, no custom `llama.cpp` build.

> Status: the streaming pass-through proxy works. Save/restore and the cache engine are next.

## Why

- `llama-server` keeps a prefix cache **in RAM** and only for a live slot.
- It can save/restore a slot to disk, but nothing drives it: no LRU, no session keying, no
  restore on boot, no warming.
- Hybrid / recurrent models cannot rewind state, so a wrong or missing restore means a full
  re-prefill — tens of seconds on constrained hardware.

## Requirements

- Python 3.11+
- A recent stock `llama-server` started with `--slot-save-path`
- Its `/slots` save/restore endpoints available

## Install

Once published:

```sh
uv tool install llama-prefix-cache
# or add it to a project
uv add llama-prefix-cache
```

Until then, run it from a checkout:

```sh
uv sync
uv run llama-prefix-cache --help
```

## Usage

```sh
llama-prefix-cache serve
```

The project works in the current directory: the default config is `./config.toml`, the default
index database is `./cache.db`, and the default store directory (slot files) is `./store`, all
relative to where you run it. `example/` is a ready-to-copy working directory with that layout.

```toml
upstream = "http://127.0.0.1:8081"
host = "127.0.0.1"
port = 8080
path = "store"
db = "cache.db"
store_plugin = "dummy"
client_plugins = ["open-code"]
```

Flags beat the file, the file beats built-in defaults. Use `--config PATH` to read a
different file; a missing file just means defaults. Unknown keys are rejected so typos
cannot pass silently.

Planned:

```sh
llama-prefix-cache status
llama-prefix-cache warm
llama-prefix-cache prune --dry-run
```

## Design principles

- **Stock only.** Only public `llama-server` HTTP endpoints; no source patches.
- **Exact tokens, not guesses.** Cache keys are token sequences, not normalized text.
- **Fail loud.** A state that does not match should cold-prefill and say so, never return
  silently wrong output.
- **Bounded disk.** Explicit budget, LRU eviction, orphan cleanup.
- **Zero config first.** Per-client adapters are opt-in, not required.

## Development

The toolchain is the Astral stack: `uv` for environments, `ruff` for linting and
formatting, `ty` for type checking. All three are dev-only dependencies.

```sh
uv sync          # create the environment and install dev tools
make check       # ruff check + ty check
make format      # ruff format + autofix
make lint        # ruff check only
make typecheck   # ty check only
```

## Layout

```
src/llama_prefix_cache/
  cli.py          command-line entry point
  app.py          plugin wiring
  proxy.py        streaming pass-through proxy
  backend/
    backend.py    inference backend seam
    llama.py      llama-server backend
```

## License

TBD.
